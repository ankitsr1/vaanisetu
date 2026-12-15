"""Hardened FastAPI router for VaaniSetu Document AI (/v1/documents/*)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
import time
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.document_ai import (
    MAX_DOC_PAGES,
    MAX_DOC_UPLOAD_BYTES,
    MAX_SPEAK_CHARS,
    SCHEMA_MODES,
    DocumentAIProcessor,
    DocumentValidationError,
    answer_document_question,
    build_exported_document,
    classify_document_custom,
    compute_batch_vlm_deadline,
    detect_document_format,
    extract_structured_schema,
    get_document_workflow_templates,
    normalize_redacted_placeholders,
    redact_boxes_inplace,
    redact_document_pii,
    resolve_schema_mode,
    safe_extract_zip_entries,
    split_document_bundle,
    translate_document_batch,
)
from backend.pipeline.indian_medicine_matcher import medicine_catalog
from backend.pipeline.indic_roll_reconciler import (
    MAX_CARDS_PER_PAGE,
    MAX_RECONCILE_RECORDS,
    MAX_RECONCILE_SERIAL,
    reconcile_multi_page_serial_records,
)
from backend.pipeline.opd_handwriting_engine import deep_review
from backend.pipeline.opd_prescription import (
    CatalogSearchRequest,
    PrescriptionReviewRequest,
    process_opd_prescription,
    review_medicine_lines,
)
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.security.guard import (
    AdaptiveTokenBucketRateLimiter,
    ConcurrentStreamGuard,
    SecurityPolicy,
    SlidingWindowRateLimiter,
    TokenBucketPolicy,
    assert_max_json_depth,
)
from backend.security.ip_stealth import (
    sanitize_public_error,
    sanitize_public_payload,
    sanitize_public_text,
)
from backend.storage.category_store import DocumentCategoryStore

DEFAULT_DOCS_PER_MIN_LIMIT = 10
DEFAULT_TTS_PER_MIN_LIMIT = 120
MAX_EXPORT_TEXT_CHARS = 120_000


class DocumentSpeakRequest(BaseModel):
    """Validated payload for synthesizing extracted/translated document text aloud."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=MAX_SPEAK_CHARS)
    target_lang: str = Field(default="hi", min_length=2, max_length=24)
    speaker: str = Field(default="auto", max_length=40)


class DocumentReconcileBatchRequest(BaseModel):
    """Validated OOM-safe batch request for multi-page Indic roll reconciliation (CWE-400)."""

    model_config = ConfigDict(extra="forbid")

    pages: list[dict[str, Any]] | None = Field(default=None, min_length=1, max_length=250)
    records: list[dict[str, Any]] | None = Field(
        default=None, min_length=1, max_length=MAX_RECONCILE_RECORDS
    )
    cover_sheet_total: int | None = Field(default=None, ge=0, le=MAX_RECONCILE_SERIAL)
    cards_per_page: int = Field(default=30, ge=1, le=MAX_CARDS_PER_PAGE)
    max_delta_percent: float = Field(default=0.5, ge=0.0, le=100.0)
    anonymize_ids: bool = Field(default=False)

    @staticmethod
    def _validate_serial_item(rec: dict[str, Any]) -> None:
        sr = rec.get("serial_no")
        if sr is None:
            return
        if isinstance(sr, bool):
            raise ValueError("serial_no cannot be boolean")
        try:
            sr_int = int(sr)
        except (TypeError, ValueError) as exc:
            raise ValueError("serial_no must be a bounded integer") from exc
        if sr_int < 1 or sr_int > MAX_RECONCILE_SERIAL:
            raise ValueError(f"serial_no must be between 1 and {MAX_RECONCILE_SERIAL}")

    @field_validator("pages")
    @classmethod
    def _validate_pages(
        cls, value: list[dict[str, Any]] | None
    ) -> list[dict[str, Any]] | None:
        if value is None:
            return None
        total_rows = 0
        for page_obj in value:
            assert_max_json_depth(page_obj, max_depth=6)
            recs = page_obj.get("records")
            if isinstance(recs, list):
                total_rows += len(recs)
                if total_rows > MAX_RECONCILE_RECORDS:
                    raise ValueError(
                        f"Total records in reconcile-batch cannot exceed {MAX_RECONCILE_RECORDS}"
                    )
                for item in recs:
                    if isinstance(item, dict):
                        cls._validate_serial_item(item)
        return value

    @field_validator("records")
    @classmethod
    def _validate_records(
        cls, value: list[dict[str, Any]] | None
    ) -> list[dict[str, Any]] | None:
        if value is None:
            return None
        if len(value) > MAX_RECONCILE_RECORDS:
            raise ValueError(
                f"Record count in reconcile-batch cannot exceed {MAX_RECONCILE_RECORDS}"
            )
        for item in value:
            assert_max_json_depth(item, max_depth=4)
            cls._validate_serial_item(item)
        return value

    @model_validator(mode="after")
    def _require_pages_or_records(self) -> DocumentReconcileBatchRequest:
        if not self.pages and not self.records:
            raise ValueError("Either pages or records must be provided")
        return self


class DocumentExportRequest(BaseModel):
    """Validated stateless export request generating DOCX / print-HTML / MD / JSON / CSV."""

    model_config = ConfigDict(extra="forbid")

    export_format: str = Field(..., min_length=2, max_length=8)
    filename: str = Field(default="vaanisetu_document", max_length=160)
    target_lang: str = Field(default="hi", min_length=2, max_length=24)
    target_language_name: str = Field(default="Hindi", max_length=64)
    doc_category: str = Field(default="DIGITAL_DOC", max_length=48)
    markdown: str = Field(default="", max_length=MAX_EXPORT_TEXT_CHARS)
    html: str = Field(default="", max_length=MAX_EXPORT_TEXT_CHARS)
    csv: str = Field(default="", max_length=MAX_EXPORT_TEXT_CHARS)
    fields: dict[str, str] = Field(default_factory=dict)
    validation_report: dict[str, Any] = Field(default_factory=dict)

    @field_validator("fields")
    @classmethod
    def _validate_fields(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 128:
            raise ValueError("Extracted fields dictionary exceeds 128 entries")
        for k, v in value.items():
            if len(k) > 120 or len(v) > 4000:
                raise ValueError("Extracted field key/value exceeds maximum character bound")
        return value

    @field_validator("validation_report")
    @classmethod
    def _validate_report(cls, value: dict[str, Any]) -> dict[str, Any]:
        assert_max_json_depth(value)
        return value


class DocumentQARequest(BaseModel):
    """Validated stateless Ask-This-Document question request (with optional 24 kHz voice)."""

    model_config = ConfigDict(extra="forbid")

    extracted_markdown: str = Field(default="", max_length=MAX_EXPORT_TEXT_CHARS)
    translated_markdown: str = Field(default="", max_length=MAX_EXPORT_TEXT_CHARS)
    question: str = Field(..., min_length=2, max_length=500)
    target_lang: str = Field(default="hi", min_length=2, max_length=24)
    speak_answer: bool = Field(default=False)


def create_document_ai_router(
    *,
    runtime_getter: Callable[[], Any],
    resolver: HometownResolver | None = None,
    security_policy: SecurityPolicy | None = None,
    tone_adapter: RegisterToneAdapter | None = None,
    processor: DocumentAIProcessor | None = None,
    category_store: DocumentCategoryStore | None = None,
    gpu_semaphore: asyncio.Semaphore | None = None,
    rate_limiter: SlidingWindowRateLimiter | AdaptiveTokenBucketRateLimiter | None = None,
    stream_guard: ConcurrentStreamGuard | None = None,
) -> APIRouter:
    """Create FastAPI router exposing /v1/documents/*, /process-stream SSE, and /speak."""
    router = APIRouter(prefix="/v1/documents", tags=["document-ai"])
    shared_resolver = resolver or HometownResolver()
    shared_sec = security_policy or SecurityPolicy()
    shared_tone = tone_adapter or RegisterToneAdapter()
    shared_proc = processor or DocumentAIProcessor(
        resolver=shared_resolver, tone_adapter=shared_tone
    )
    shared_cat_store = category_store or DocumentCategoryStore()
    shared_sem = gpu_semaphore or asyncio.Semaphore(1)
    shared_stream_guard = stream_guard or ConcurrentStreamGuard(max_total=16, max_per_ip=3)
    doc_sem = asyncio.Semaphore(
        max(2, int(os.environ.get("VAANISETU_DOC_CONCURRENCY", "4")))
    )
    effective_docs_limit = max(
        1,
        int(os.environ.get("VAANISETU_DOCS_PER_MIN", str(DEFAULT_DOCS_PER_MIN_LIMIT))),
    )
    effective_tts_limit = max(
        30,
        int(os.environ.get("VAANISETU_TTS_PER_MIN", str(DEFAULT_TTS_PER_MIN_LIMIT))),
    )
    doc_rl: SlidingWindowRateLimiter | AdaptiveTokenBucketRateLimiter = (
        rate_limiter
        or AdaptiveTokenBucketRateLimiter(
            policies={
                "heavy_doc": TokenBucketPolicy(
                    capacity=float(effective_docs_limit),
                    refill_per_sec=float(effective_docs_limit) / 60.0,
                ),
                "lightweight_tts": TokenBucketPolicy(
                    capacity=float(effective_tts_limit),
                    refill_per_sec=float(effective_tts_limit) / 60.0,
                ),
                "lightweight_qa": TokenBucketPolicy(
                    capacity=90.0,
                    refill_per_sec=90.0 / 60.0,
                ),
            }
        )
    )

    def _guard_http(request: Request, *, route_class: str = "heavy_doc") -> str:
        return shared_sec.enforce_http_guard(
            request,
            rate_limiter=doc_rl,
            route_class=route_class,
            rate_detail=f"Document AI rate limit exceeded for route class {route_class}",
        )

    @router.post('/opd-prescription')
    async def opd_prescription(request: Request, deep_read: bool = False) -> Response:
        _guard_http(request)
        if request.headers.get('content-type', '').split(';', 1)[0].lower() not in {
            'image/jpeg', 'image/png', 'image/webp', 'image/gif', 'image/bmp',
            'image/x-ms-bmp', 'application/octet-stream',
        }:
            raise HTTPException(415, 'Send one still JPEG, PNG, WebP, GIF or BMP image.')
        async with doc_sem:
            data = bytearray()
            async for chunk in request.stream():
                if len(data) + len(chunk) > MAX_DOC_UPLOAD_BYTES:
                    raise HTTPException(413, 'Prescription image exceeds 15 MiB.')
                data.extend(chunk)
            try:
                async with shared_sem:
                    token = deep_review.set(deep_read)
                    try:
                        result = await asyncio.to_thread(
                            process_opd_prescription, shared_proc, bytes(data)
                        )
                    finally:
                        deep_review.reset(token)
            except DocumentValidationError as exc:
                raise HTTPException(exc.status_code, sanitize_public_error(exc)) from exc
        text_fields = result.model_dump(mode='json', exclude={'enhanced_preview_b64'})
        from backend.opd_api.clinical_safety_rules import (  # noqa: PLC0415
            apply_clinical_safety_enrichment,
        )

        enriched = apply_clinical_safety_enrichment(
            text_fields,
            page_width=result.original_dimensions[0],
            page_height=result.original_dimensions[1],
        )
        payload = sanitize_public_payload(enriched)
        # The processor encodes a freshly generated JPEG. Text substitutions corrupt this field.
        payload['enhanced_preview_b64'] = result.enhanced_preview_b64
        return Response(
            json.dumps(payload, ensure_ascii=False),
            media_type='application/json', headers={'Cache-Control': 'no-store'},
        )

    @router.post("/opd-prescription/catalog")
    async def search_opd_catalog(request: Request, body: CatalogSearchRequest) -> Response:
        _guard_http(request, route_class="lightweight_qa")
        async with doc_sem:
            entries = await asyncio.to_thread(medicine_catalog().search, body.query, body.form)
        return Response(
            json.dumps(sanitize_public_payload([item.model_dump() for item in entries])),
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/opd-prescription/review")
    async def review_opd_prescription(
        request: Request, body: PrescriptionReviewRequest,
    ) -> Response:
        _guard_http(request, route_class="lightweight_qa")
        async with doc_sem:
            result = await asyncio.to_thread(review_medicine_lines, body.lines)
        return Response(
            json.dumps(sanitize_public_payload(result.model_dump(mode="json")), ensure_ascii=False),
            media_type="application/json", headers={"Cache-Control": "no-store"},
        )

    @router.get("/capabilities")
    async def capabilities() -> dict[str, Any]:
        return {
            "brand": "VaaniSetu Document AI (वाणीसेतु Document AI)",
            "supported_formats": [
                "pdf",
                "png",
                "jpg",
                "jpeg",
                "webp",
                "bmp",
                "tiff",
                "tif",
                "gif",
                "docx",
                "xlsx",
                "pptx",
                "html",
                "htm",
                "csv",
                "tsv",
                "json",
                "txt",
                "md",
                "zip",
            ],
            "export_formats": ["docx", "xlsx", "html", "md", "json", "csv"],
            "document_ai_pillars": [
                "parse",
                "extract",
                "classify",
                "split",
                "translate",
            ],
            "max_upload_bytes": MAX_DOC_UPLOAD_BYTES,
            "max_pages": MAX_DOC_PAGES,
            "max_speak_chars": MAX_SPEAK_CHARS,
            "languages": len(shared_resolver.list_languages()),
            "templates_count": len(get_document_workflow_templates()),
            "bytes_stored_on_disk": 0,
            "dpdp_pii_redaction": True,
            "features": [
                "page_first_indexing",
                "bounding_box_grounding",
                "blur_glare_dewarp_enhancer",
                "stage0_digital_office_routing",
                "auto_category_classifier",
                "vlm_routing_vaani_vision_pro",
                "indian_id_gst_tax_checksums",
                "general_picture_scene_mode",
                "structured_schema_templates",
                "translated_docx_html_exports",
                "grounded_document_qa_24khz",
                "layout_reading_order",
                "table_markdown_csv_json",
                "key_value_fields",
                "direct_22x22_translation",
                "voice_read_aloud_24khz",
                "streaming_sse",
                "coordinate_field_bboxes",
                "adaptive_token_bucket_rate_limit",
                "auto_template_inference",
                "unified_id_taxonomy",
                "vaani_vision_accelerated",
            ],
            "schema_modes": list(SCHEMA_MODES),
        }

    def _parse_json_list_form(
        raw: str,
        field_name: str,
        *,
        normalize_strings_as: str | None = None,
    ) -> list[dict[str, Any]] | None:
        cleaned = (raw or "").strip()
        if not cleaned:
            return None
        if len(cleaned) > 65_536:
            raise HTTPException(status_code=400, detail=f"{field_name} exceeds 64 KiB JSON limit")
        try:
            parsed = json.loads(cleaned)
            assert_max_json_depth(parsed, max_depth=8)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid JSON in {field_name}: {exc}"
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid {field_name}: {exc}") from exc
        if not isinstance(parsed, list):
            raise HTTPException(
                status_code=400, detail=f"{field_name} must be a JSON array"
            )
        if len(parsed) > 32:
            raise HTTPException(
                status_code=400, detail=f"{field_name} exceeds 32 item limit"
            )
        normalized: list[dict[str, Any]] = []
        for item in parsed:
            if isinstance(item, dict):
                normalized.append(item)
            elif isinstance(item, str) and normalize_strings_as:
                sval = item.strip()
                if sval:
                    if normalize_strings_as == "name":
                        normalized.append({"name": sval, "type": "string"})
                    elif normalize_strings_as == "type":
                        normalized.append({"type": sval, "description": sval})
        return normalized

    async def _read_upload_limited(upload: UploadFile) -> bytes:
        raw_bytes = await upload.read(MAX_DOC_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_DOC_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds {MAX_DOC_UPLOAD_BYTES // (1024 * 1024)} MB limit",
            )
        return raw_bytes

    def _attach_resolved_category(payload: dict[str, Any]) -> dict[str, Any]:
        """Persist & attach built-in or newly discovered document category in SQLite WAL."""
        prov = payload.get("resolved_category") or {}
        raw_label = ""
        inferred_fields: list[str] | None = None
        if isinstance(prov, dict):
            raw_label = str(prov.get("label") or "").strip()
            sf = prov.get("schema_fields")
            if isinstance(sf, list) and sf:
                inferred_fields = [str(x) for x in sf if str(x).strip()]
        if not raw_label:
            ext = payload.get("extracted_data") or {}
            if isinstance(ext, dict):
                raw_label = str(ext.get("document_type") or "").strip()
            if not raw_label:
                raw_label = str(payload.get("doc_category") or "General Document")
        rec, is_new = shared_cat_store.resolve_or_create_category(raw_label, inferred_fields)
        payload["resolved_category"] = {
            **rec.to_dict(),
            "is_newly_created": is_new,
        }
        return sanitize_public_payload(payload)

    @router.get("/categories")
    async def list_categories() -> dict[str, Any]:
        return {
            "categories": await asyncio.to_thread(shared_cat_store.list_categories),
            "bytes_stored_on_disk": 0,
            "persistence": "sqlite_wal",
            "dpdp_compliant": True,
        }

    @router.get("/templates")
    async def list_templates() -> dict[str, Any]:
        return {
            "templates": get_document_workflow_templates(),
            "bytes_stored_on_disk": 0,
            "dpdp_compliant": True,
        }

    def _merge_zip_results(fname: str, batch_items: list[dict[str, Any]]) -> dict[str, Any]:
        if not batch_items:
            raise DocumentValidationError(
                "ZIP archive contains no readable document entries.", status_code=400
            )
        first = dict(batch_items[0])
        first["filename"] = fname[:160]
        first["detected_format"] = "zip"
        first["page_count"] = sum(int(i.get("page_count", 1)) for i in batch_items)
        first["redacted_count"] = sum(int(i.get("redacted_count", 0)) for i in batch_items)
        first["dropped_garbage_count"] = sum(
            int(i.get("dropped_garbage_count", 0)) for i in batch_items
        )
        first["markdown"] = "\n\n---\n\n".join(
            f"## {i['filename']}\n\n{i.get('markdown', '')}" for i in batch_items
        ).strip()
        first["translated_markdown"] = "\n\n---\n\n".join(
            f"## {i['filename']}\n\n{i.get('translated_markdown', '')}" for i in batch_items
        ).strip()
        first["raw_text"] = "\n\n".join(str(i.get("raw_text", "")) for i in batch_items).strip()
        first["translated_text"] = "\n\n".join(
            str(i.get("translated_text", "")) for i in batch_items
        ).strip()
        all_field_boxes: list[dict[str, Any]] = []
        for idx, item in enumerate(batch_items, start=1):
            for fb in item.get("field_boxes") or []:
                fb_copy = dict(fb)
                fb_copy.setdefault("page", idx)
                all_field_boxes.append(fb_copy)
        if all_field_boxes:
            first["field_boxes"] = all_field_boxes
        first["batch_count"] = len(batch_items)
        first["batch_results"] = batch_items
        return first

    @router.post("/process")
    async def process_document(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        target_lang: Annotated[str, Form()] = "hi",
        domain: Annotated[str, Form()] = "general",
        schema_mode: Annotated[str, Form()] = "auto",
        output_format: Annotated[str, Form()] = "all",
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = False,
        translate: Annotated[bool, Form()] = False,
        generate_audio: Annotated[bool, Form()] = False,
        force_auto_crop: Annotated[bool, Form()] = True,
    ) -> dict[str, Any]:
        _guard_http(request, route_class="heavy_doc")
        fmt_norm = output_format.strip().lower()
        if fmt_norm not in {"all", "markdown", "json", "html", "csv"}:
            raise HTTPException(
                status_code=400,
                detail="Unsupported output_format; expected all, markdown, json, html, or csv",
            )

        # Read up to limit+1 bytes safely in RAM without disk buffering
        raw_bytes = await _read_upload_limited(file)
        fname = file.filename or "upload.bin"

        try:
            async with doc_sem:
                rt = await asyncio.to_thread(runtime_getter)
                if raw_bytes.startswith(b"PK\x03\x04") and fname.lower().endswith(".zip"):
                    zip_entries = await asyncio.to_thread(safe_extract_zip_entries, raw_bytes)
                    zip_vlm_deadline = compute_batch_vlm_deadline(len(zip_entries))

                    def _process_zip_item(entry: tuple[str, bytes]) -> dict[str, Any]:
                        entry_name, entry_bytes = entry
                        sub_res = shared_proc.process_document(
                            data=entry_bytes,
                            filename=entry_name,
                            target_lang=target_lang,
                            domain=domain,
                            schema_mode=schema_mode,
                            page_range=page_range or None,
                            redact_pii=redact_pii,
                            translate=translate,
                            generate_audio=False,
                            mt_stage=rt.mt,
                            tts_stage=rt.tts,
                            vlm_deadline=zip_vlm_deadline,
                            force_auto_crop=force_auto_crop,
                        )
                        return sub_res.to_dict(output_format=fmt_norm)

                    def _run_zip_batch() -> list[dict[str, Any]]:
                        if len(zip_entries) <= 1:
                            return [_process_zip_item(zip_entries[0])] if zip_entries else []
                        with ThreadPoolExecutor(max_workers=min(4, len(zip_entries))) as pool:
                            return list(pool.map(_process_zip_item, zip_entries))

                    batch_items = await asyncio.to_thread(_run_zip_batch)
                    return await asyncio.to_thread(
                        _attach_resolved_category, _merge_zip_results(fname, batch_items)
                    )

                result = await asyncio.to_thread(
                    shared_proc.process_document,
                    data=raw_bytes,
                    filename=fname,
                    target_lang=target_lang,
                    domain=domain,
                    schema_mode=schema_mode,
                    page_range=page_range or None,
                    redact_pii=redact_pii,
                    translate=translate,
                    generate_audio=generate_audio,
                    mt_stage=rt.mt,
                    tts_stage=rt.tts,
                    force_auto_crop=force_auto_crop,
                )
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

        return await asyncio.to_thread(
            _attach_resolved_category, result.to_dict(output_format=fmt_norm)
        )

    @router.post("/process-stream")
    async def process_document_stream(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        target_lang: Annotated[str, Form()] = "hi",
        domain: Annotated[str, Form()] = "general",
        schema_mode: Annotated[str, Form()] = "auto",
        output_format: Annotated[str, Form()] = "all",
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = False,
        translate: Annotated[bool, Form()] = False,
        generate_audio: Annotated[bool, Form()] = False,
        force_auto_crop: Annotated[bool, Form()] = True,
    ) -> StreamingResponse:
        """Stream progressive SSE events (page previews <200ms + final full payload) in RAM."""
        client_ip = _guard_http(request, route_class="heavy_doc")
        fmt_norm = output_format.strip().lower()
        if fmt_norm not in {"all", "markdown", "json", "html", "csv"}:
            raise HTTPException(
                status_code=400,
                detail="Unsupported output_format; expected all, markdown, json, html, or csv",
            )
        raw_bytes = await _read_upload_limited(file)
        fname = file.filename or "upload.bin"

        try:
            schema_clean = resolve_schema_mode(schema_mode)
            domain_clean = domain.strip().lower()
            tone_domain = (
                "general"
                if domain_clean in {"picture", "scene", "id", "id_kyc"}
                else domain_clean
            )
            shared_tone.parse_domain(tone_domain)
            shared_resolver.resolve(target_lang)
            is_zip = raw_bytes.startswith(b"PK\x03\x04") and fname.lower().endswith(".zip")
            fmt = "zip" if is_zip else detect_document_format(raw_bytes, fname)
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

        if not shared_stream_guard.acquire(client_ip):
            raise HTTPException(
                status_code=429,
                detail="Concurrent Document AI SSE stream limit reached for client IP.",
            )

        def _format_sse(event_name: str, payload_obj: dict[str, Any]) -> str:
            return f"event: {event_name}\ndata: {json.dumps(payload_obj, ensure_ascii=False)}\n\n"

        async def _stream_inner() -> AsyncIterator[str]:
            t0 = time.perf_counter()
            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
            cancel_event = threading.Event()
            completed_cleanly = False

            def _emit_stage(stage_name: str, percent: int, message: str) -> None:
                if cancel_event.is_set():
                    return
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    (
                        "stage",
                        {
                            "stage": stage_name,
                            "percent": int(percent),
                            "message": sanitize_public_text(message),
                            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                        },
                    ),
                )

            async with doc_sem:
                rt = await asyncio.to_thread(runtime_getter)

                def _produce_events() -> None:
                    try:
                        _emit_stage(
                            "uploading",
                            16,
                            f"Validated {fname} in RAM (0 B disk)...",
                        )
                        if fmt == "pdf":
                            _emit_stage(
                                "enhancing",
                                38,
                                "Preparing PDF pages & auto-crop enhancements...",
                            )
                            records: list[dict[str, Any]] = []
                            total_pages = 1
                            engine_used = "pdf_native"
                            used_ocr = False
                            for rec, tot in shared_proc.iter_pdf_page_records(
                                raw_bytes,
                                domain=domain_clean,
                                page_range=page_range or None,
                                cancel_event=cancel_event,
                            ):
                                if cancel_event.is_set():
                                    break
                                total_pages = tot
                                if rec.get("used_ocr"):
                                    used_ocr = True
                                    engine_used = str(rec.get("engine_used", "pdf_ocr"))
                                elif not used_ocr and rec.get("engine_used") == "pypdf_native":
                                    engine_used = "pypdf_native"
                                records.append(rec)
                                page_pct = min(86, 44 + int((len(records) / max(1, tot)) * 40))
                                pg_eng = sanitize_public_text(
                                    str(rec.get("engine_used", engine_used))
                                )
                                _emit_stage(
                                    "vlm_verify" if used_ocr else "ocr",
                                    page_pct,
                                    f"Processed page {rec['page']}/{tot} ({pg_eng})...",
                                )
                                stream_text = str(rec.get("text", ""))
                                stream_boxes = list(rec.get("boxes", [])[:24])
                                if redact_pii:
                                    stream_text, _ = redact_document_pii(stream_text)
                                    stream_text = normalize_redacted_placeholders(stream_text)
                                    stream_boxes = redact_boxes_inplace(stream_boxes)
                                loop.call_soon_threadsafe(
                                    queue.put_nowait,
                                    (
                                        "page",
                                        {
                                            "page": rec["page"],
                                            "total_pages": tot,
                                            "ocr_engine": sanitize_public_text(
                                                str(rec.get("engine_used", engine_used))
                                            ),
                                            "text": stream_text,
                                            "preview": rec.get("preview"),
                                            "boxes": stream_boxes,
                                            "image_quality": {
                                                k: v
                                                for k, v in (rec.get("quality") or {}).items()
                                                if k != "_clean_meta"
                                            },
                                            "elapsed_ms": round(
                                                (time.perf_counter() - t0) * 1000.0, 2
                                            ),
                                        },
                                    ),
                                )
                            if cancel_event.is_set():
                                return
                            _emit_stage(
                                "finalizing",
                                98,
                                "Finalizing Clean Text, JSON & missing-field checks...",
                            )
                            extracted = shared_proc._assemble_pdf_records(
                                records,
                                total_pages=total_pages,
                                engine_used=engine_used,
                                page_range=page_range or None,
                            )
                            res = shared_proc._finalize_extracted_to_result(
                                t0=t0,
                                fmt="pdf",
                                filename=fname,
                                target_lang=target_lang,
                                domain_clean=domain_clean,
                                schema_clean=schema_clean,
                                redact_pii=redact_pii,
                                translate=translate,
                                generate_audio=generate_audio,
                                mt_stage=rt.mt,
                                tts_stage=rt.tts,
                                extracted_tuple=extracted,
                            )
                            loop.call_soon_threadsafe(
                                queue.put_nowait,
                                (
                                    "complete",
                                    _attach_resolved_category(res.to_dict(output_format=fmt_norm)),
                                ),
                            )
                        elif fmt == "zip":
                            _emit_stage(
                                "enhancing",
                                38,
                                "Extracting ZIP bundle entries safely in RAM...",
                            )
                            entries = safe_extract_zip_entries(raw_bytes)
                            total_entries = len(entries)
                            zip_vlm_deadline = compute_batch_vlm_deadline(total_entries)

                            def _run_entry(item: tuple[int, tuple[str, bytes]]) -> dict[str, Any]:
                                idx, (entry_name, entry_bytes) = item
                                sub_res = shared_proc.process_document(
                                    data=entry_bytes,
                                    filename=entry_name,
                                    target_lang=target_lang,
                                    domain=domain,
                                    schema_mode=schema_mode,
                                    page_range=page_range or None,
                                    redact_pii=redact_pii,
                                    translate=translate,
                                    generate_audio=False,
                                    mt_stage=rt.mt,
                                    tts_stage=rt.tts,
                                    vlm_deadline=zip_vlm_deadline,
                                    force_auto_crop=force_auto_crop,
                                )
                                sub_dict = sub_res.to_dict(output_format=fmt_norm)
                                previews = sub_dict.get("page_previews") or []
                                entry_pct = min(
                                    90, 46 + int((idx / max(1, total_entries)) * 42)
                                )
                                _emit_stage(
                                    "ocr",
                                    entry_pct,
                                    f"Extracted {entry_name} ({idx}/{total_entries})...",
                                )
                                loop.call_soon_threadsafe(
                                    queue.put_nowait,
                                    (
                                        "page",
                                        {
                                            "page": idx,
                                            "total_pages": total_entries,
                                            "filename": entry_name,
                                            "ocr_engine": sanitize_public_text(
                                                str(sub_dict.get("ocr_engine", ""))
                                            ),
                                            "text": sub_dict.get("markdown", ""),
                                            "preview": previews[0] if previews else None,
                                            "boxes": (sub_dict.get("bounding_boxes") or [])[:24],
                                            "image_quality": sub_dict.get("image_quality", {}),
                                            "elapsed_ms": round(
                                                (time.perf_counter() - t0) * 1000.0, 2
                                            ),
                                        },
                                    ),
                                )
                                return sub_dict

                            if len(entries) <= 1:
                                batch_items = [_run_entry((1, entries[0]))] if entries else []
                            else:
                                with ThreadPoolExecutor(
                                    max_workers=min(4, len(entries))
                                ) as pool:
                                    batch_items = list(
                                        pool.map(_run_entry, enumerate(entries, start=1))
                                    )
                            _emit_stage("finalizing", 98, "Finalizing bundle Clean Output...")
                            merged = _attach_resolved_category(
                                _merge_zip_results(fname, batch_items)
                            )
                            loop.call_soon_threadsafe(queue.put_nowait, ("complete", merged))
                        else:
                            res = shared_proc.process_document(
                                data=raw_bytes,
                                filename=fname,
                                target_lang=target_lang,
                                domain=domain,
                                schema_mode=schema_mode,
                                page_range=page_range or None,
                                redact_pii=redact_pii,
                                translate=translate,
                                generate_audio=generate_audio,
                                mt_stage=rt.mt,
                                tts_stage=rt.tts,
                                force_auto_crop=force_auto_crop,
                                progress_callback=_emit_stage,
                            )
                            _emit_stage(
                                "finalizing",
                                98,
                                "Finalizing Clean Text, JSON & category persistence...",
                            )
                            res_dict = _attach_resolved_category(
                                res.to_dict(output_format=fmt_norm)
                            )
                            previews = res_dict.get("page_previews") or []
                            loop.call_soon_threadsafe(
                                queue.put_nowait,
                                (
                                    "page",
                                    {
                                        "page": 1,
                                        "total_pages": res_dict.get("page_count", 1),
                                        "ocr_engine": sanitize_public_text(
                                            str(res_dict.get("ocr_engine", ""))
                                        ),
                                        "text": res_dict.get("markdown", ""),
                                        "preview": previews[0] if previews else None,
                                        "boxes": (res_dict.get("bounding_boxes") or [])[:24],
                                        "image_quality": res_dict.get("image_quality", {}),
                                        "elapsed_ms": round(
                                            (time.perf_counter() - t0) * 1000.0, 2
                                        ),
                                    },
                                ),
                            )
                            loop.call_soon_threadsafe(queue.put_nowait, ("complete", res_dict))
                    except DocumentValidationError as exc:
                        loop.call_soon_threadsafe(
                            queue.put_nowait,
                            (
                                "error",
                                {
                                    "status_code": exc.status_code,
                                    "detail": sanitize_public_error(exc),
                                },
                            ),
                        )
                    except ValueError as exc:
                        loop.call_soon_threadsafe(
                            queue.put_nowait,
                            ("error", {"status_code": 400, "detail": sanitize_public_error(exc)}),
                        )
                    except Exception:  # noqa: BLE001
                        loop.call_soon_threadsafe(
                            queue.put_nowait,
                            ("error", {"status_code": 500, "detail": "Streaming parse error"}),
                        )
                    finally:
                        loop.call_soon_threadsafe(queue.put_nowait, None)

                worker = asyncio.create_task(asyncio.to_thread(_produce_events))
                try:
                    while True:
                        if await request.is_disconnected():
                            cancel_event.set()
                            break
                        try:
                            item = await asyncio.wait_for(queue.get(), timeout=0.4)
                        except TimeoutError:
                            continue
                        if item is None:
                            completed_cleanly = True
                            break
                        ev_name, ev_payload = item
                        yield _format_sse(ev_name, ev_payload)
                        if ev_name in {"complete", "error"}:
                            completed_cleanly = True
                            break
                finally:
                    if not completed_cleanly:
                        cancel_event.set()
                    with contextlib.suppress(asyncio.CancelledError):
                        await worker

        async def _event_stream() -> AsyncIterator[str]:
            try:
                async for chunk in _stream_inner():
                    yield chunk
            finally:
                shared_stream_guard.release(client_ip)

        return StreamingResponse(
            _event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, private, must-revalidate",
                "X-Accel-Buffering": "no",
                "X-VaaniSetu-Disk-Audio": "0",
            },
        )

    @router.post("/extract")
    async def extract_document_fields(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        fields_schema: Annotated[str, Form()] = "",
        template_id: Annotated[str, Form()] = "",
        target_lang: Annotated[str, Form()] = "hi",
        domain: Annotated[str, Form()] = "general",
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = False,
        force_auto_crop: Annotated[bool, Form()] = True,
    ) -> dict[str, Any]:
        _guard_http(request)
        raw_bytes = await _read_upload_limited(file)
        parsed_schema = _parse_json_list_form(
            fields_schema, "fields_schema", normalize_strings_as="name"
        )
        try:
            async with doc_sem:
                out = await asyncio.to_thread(
                    extract_structured_schema,
                    shared_proc,
                    data=raw_bytes,
                    filename=file.filename or "document.bin",
                    fields_schema=parsed_schema,
                    template_id=template_id or None,
                    target_lang=target_lang,
                    domain=domain,
                    redact_pii=redact_pii,
                    page_range=page_range or None,
                    force_auto_crop=force_auto_crop,
                )
                return await asyncio.to_thread(_attach_resolved_category, out)
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

    @router.post("/classify")
    async def classify_document(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        categories: Annotated[str, Form()] = "",
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = False,
    ) -> dict[str, Any]:
        _guard_http(request)
        raw_bytes = await _read_upload_limited(file)
        parsed_cats = _parse_json_list_form(
            categories, "categories", normalize_strings_as="type"
        )
        cat_clean = (
            [
                {
                    "type": str(c.get("type", "")).strip(),
                    "description": str(c.get("description", "")).strip(),
                }
                for c in parsed_cats
            ]
            if parsed_cats is not None
            else None
        )
        try:
            async with doc_sem:
                out_cls = await asyncio.to_thread(
                    classify_document_custom,
                    shared_proc,
                    data=raw_bytes,
                    filename=file.filename or "document.bin",
                    categories=cat_clean,
                    redact_pii=redact_pii,
                    page_range=page_range or None,
                )
                return sanitize_public_payload(out_cls)
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

    @router.post("/split")
    async def split_document(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        categories: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = False,
    ) -> dict[str, Any]:
        _guard_http(request)
        raw_bytes = await _read_upload_limited(file)
        parsed_cats = _parse_json_list_form(
            categories, "categories", normalize_strings_as="type"
        )
        cat_clean = (
            [
                {
                    "type": str(c.get("type", "")).strip(),
                    "description": str(c.get("description", "")).strip(),
                }
                for c in parsed_cats
            ]
            if parsed_cats is not None
            else None
        )
        try:
            async with doc_sem:
                out_spl = await asyncio.to_thread(
                    split_document_bundle,
                    shared_proc,
                    data=raw_bytes,
                    filename=file.filename or "bundle.pdf",
                    categories=cat_clean,
                    redact_pii=redact_pii,
                )
                return sanitize_public_payload(out_spl)
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

    @router.post("/translate-batch")
    async def translate_batch_endpoint(
        request: Request,
        file: Annotated[UploadFile | None, File()] = None,
        extracted_markdown: Annotated[str, Form()] = "",
        target_langs: Annotated[str, Form()] = '["hi"]',
        domain: Annotated[str, Form()] = "general",
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = False,
    ) -> dict[str, Any]:
        _guard_http(request)
        raw_bytes = await _read_upload_limited(file) if file is not None else None
        raw_langs = (target_langs or "").strip()
        parsed_langs: list[str]
        if raw_langs.startswith("["):
            if len(raw_langs) > 65_536:
                raise HTTPException(
                    status_code=400, detail="target_langs exceeds 64 KiB JSON limit"
                )
            try:
                loaded = json.loads(raw_langs)
                assert_max_json_depth(loaded, max_depth=8)
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    status_code=400, detail=f"Invalid JSON in target_langs: {exc}"
                ) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid target_langs: {exc}") from exc
            if not isinstance(loaded, list):
                raise HTTPException(
                    status_code=400, detail="target_langs must be a JSON array or comma list"
                )
            if len(loaded) > 32:
                raise HTTPException(status_code=400, detail="target_langs exceeds 32 item limit")
            parsed_langs = [str(item) for item in loaded]
        else:
            parsed_langs = [part.strip() for part in raw_langs.split(",") if part.strip()]

        try:
            async with doc_sem:
                rt = await asyncio.to_thread(runtime_getter)
                out_tx = await asyncio.to_thread(
                    translate_document_batch,
                    shared_proc,
                    data=raw_bytes,
                    filename=(file.filename if file is not None else None) or "document.txt",
                    extracted_markdown=extracted_markdown,
                    target_langs=parsed_langs,
                    domain=domain,
                    redact_pii=redact_pii,
                    page_range=page_range or None,
                    mt_stage=rt.mt,
                )
                return sanitize_public_payload(out_tx)
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

    @router.post("/export")
    async def export_document(request: Request, payload: DocumentExportRequest) -> Response:
        _guard_http(request)
        try:
            content, dl_name, media_type = await asyncio.to_thread(
                build_exported_document,
                export_format=payload.export_format,
                filename=payload.filename,
                target_lang_code=payload.target_lang,
                target_lang_name=payload.target_language_name,
                markdown_text=payload.markdown,
                html_text=payload.html,
                csv_text=payload.csv,
                fields=payload.fields,
                doc_category=payload.doc_category,
                validation_report=payload.validation_report,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{dl_name}"',
                "X-VaaniSetu-Disk-Bytes": "0",
                "Cache-Control": "no-store",
            },
        )

    @router.post("/qa")
    async def qa_document(request: Request, payload: DocumentQARequest) -> dict[str, Any]:
        _guard_http(request, route_class="lightweight_qa")
        try:
            async with doc_sem:
                rt = await asyncio.to_thread(runtime_getter)
                return await asyncio.to_thread(
                    answer_document_question,
                    extracted_markdown=payload.extracted_markdown,
                    translated_markdown=payload.translated_markdown,
                    question=payload.question,
                    target_lang=payload.target_lang,
                    mt_stage=rt.mt,
                    tts_stage=rt.tts if payload.speak_answer else None,
                    speak_answer=payload.speak_answer,
                    resolver=shared_resolver,
                    tone_adapter=shared_tone,
                )
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

    @router.post("/speak")
    async def speak_document(request: Request, payload: DocumentSpeakRequest) -> Response:
        _guard_http(request, route_class="lightweight_tts")
        try:
            match = shared_resolver.resolve(payload.target_lang)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

        speaker = match.language.female_voice if payload.speaker == "auto" else payload.speaker
        async with shared_sem:
            rt = await asyncio.to_thread(runtime_getter)
            wav_bytes, sr = await asyncio.to_thread(
                shared_proc.synthesize_audio_wav,
                text=payload.text,
                tts_stage=rt.tts,
                target_lang_code=match.language.code,
                speaker=speaker,
            )

        if not wav_bytes:
            raise HTTPException(status_code=422, detail="Unable to synthesize empty speech output")

        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={
                "X-Sample-Rate": str(sr),
                "X-VaaniSetu-Disk-Audio": "0",
                "X-DPDP-Compliant": "true",
                "Cache-Control": "no-store",
            },
        )

    @router.post("/reconcile-batch")
    async def reconcile_document_batch(
        request: Request,
        payload: DocumentReconcileBatchRequest,
    ) -> dict[str, Any]:
        _guard_http(request, route_class="lightweight_qa")
        source_items = payload.pages if payload.pages is not None else (payload.records or [])
        try:
            report = await asyncio.to_thread(
                reconcile_multi_page_serial_records,
                source_items,
                cover_sheet_total=payload.cover_sheet_total,
                cards_per_page=payload.cards_per_page,
                max_delta_percent=payload.max_delta_percent,
                anonymize_ids=payload.anonymize_ids,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc
        return sanitize_public_payload(
            {
                "status": "ok",
                "bytes_stored_on_disk": 0,
                "dpdp_compliant": True,
                "anonymized": bool(payload.anonymize_ids),
                **report,
            }
        )

    @router.post("/eci-roll-extract")
    async def extract_eci_roll_batch(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        cover_sheet_total: Annotated[int | None, Form()] = None,
        cards_per_page: Annotated[int, Form()] = 30,
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = False,
        anonymize_ids: Annotated[bool, Form()] = False,
    ) -> dict[str, Any]:
        """Extract & reconcile multi-page Indian electoral roll PDFs in RAM (0 B disk)."""
        _guard_http(request, route_class="heavy_doc")
        if cover_sheet_total is not None and (
            cover_sheet_total < 0 or cover_sheet_total > MAX_RECONCILE_SERIAL
        ):
            raise HTTPException(
                status_code=422,
                detail=f"cover_sheet_total must be between 0 and {MAX_RECONCILE_SERIAL}",
            )
        if cards_per_page < 1 or cards_per_page > MAX_CARDS_PER_PAGE:
            raise HTTPException(
                status_code=422,
                detail=f"cards_per_page must be between 1 and {MAX_CARDS_PER_PAGE}",
            )
        if len(page_range) > 64:
            raise HTTPException(status_code=422, detail="page_range too long")

        raw_bytes = await _read_upload_limited(file)
        fname = file.filename or "eci_roll.pdf"
        try:
            fmt = detect_document_format(raw_bytes, fname)
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        if fmt != "pdf":
            raise HTTPException(
                status_code=415,
                detail="Multi-page roll batch extractor requires a valid PDF upload.",
            )

        def _run_eci_batch() -> dict[str, Any]:
            page_inputs: list[dict[str, Any]] = []
            total_pages = 0
            mojibake_pages = 0
            blank_pages = 0
            loop_prevented_pages = 0
            tier2_recovered_pages = 0
            for rec, tot in shared_proc.iter_pdf_page_records(
                raw_bytes,
                domain="government",
                page_range=page_range.strip() or None,
            ):
                total_pages = int(tot)
                quality = rec.get("quality") or {}
                cmeta = quality.get("_clean_meta") or {}
                if quality.get("mojibake_rescued") or cmeta.get("mojibake_rescued"):
                    mojibake_pages += 1
                if quality.get("blank_skipped") or cmeta.get("blank_skipped"):
                    blank_pages += 1
                if quality.get("loop_prevented") or cmeta.get("loop_prevented"):
                    loop_prevented_pages += 1
                if cmeta.get("tier2_tile_recovery_used"):
                    tier2_recovered_pages += 1
                pg_text = str(rec.get("text") or "")
                if redact_pii and pg_text:
                    pg_text, _ = redact_document_pii(pg_text)
                    pg_text = normalize_redacted_placeholders(pg_text)
                page_inputs.append({"page": int(rec["page"]), "text": pg_text})

            if not page_inputs:
                raise DocumentValidationError(
                    "PDF produced zero readable roll pages", status_code=400
                )

            report = reconcile_multi_page_serial_records(
                page_inputs,
                cover_sheet_total=cover_sheet_total,
                cards_per_page=cards_per_page,
                anonymize_ids=anonymize_ids,
            )
            return {
                "status": "ok",
                "bytes_stored_on_disk": 0,
                "dpdp_compliant": True,
                "anonymized": bool(anonymize_ids),
                "total_pdf_pages": total_pages,
                "triage_summary": {
                    "mojibake_rescued_pages": mojibake_pages,
                    "blank_skipped_pages": blank_pages,
                    "loop_prevented_pages": loop_prevented_pages,
                    "tier2_recovered_pages": tier2_recovered_pages,
                },
                **report,
            }

        try:
            async with doc_sem:
                out_payload = await asyncio.to_thread(_run_eci_batch)
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc
        return sanitize_public_payload(out_payload)

    return router
