"""Hardened FastAPI router for VaaniSetu Document AI (/v1/documents/*)."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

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
    extract_structured_schema,
    get_document_workflow_templates,
    safe_extract_zip_entries,
    split_document_bundle,
    translate_document_batch,
)
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.security.guard import (
    SecurityPolicy,
    SlidingWindowRateLimiter,
    assert_max_json_depth,
)

DEFAULT_DOCS_PER_MIN_LIMIT = 10
MAX_EXPORT_TEXT_CHARS = 120_000


class DocumentSpeakRequest(BaseModel):
    """Validated payload for synthesizing extracted/translated document text aloud."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=MAX_SPEAK_CHARS)
    target_lang: str = Field(default="hi", min_length=2, max_length=24)
    speaker: str = Field(default="auto", max_length=40)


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
    gpu_semaphore: asyncio.Semaphore | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> APIRouter:
    """Create FastAPI router exposing /v1/documents/capabilities, /process, and /speak."""
    router = APIRouter(prefix="/v1/documents", tags=["document-ai"])
    shared_resolver = resolver or HometownResolver()
    shared_sec = security_policy or SecurityPolicy()
    shared_tone = tone_adapter or RegisterToneAdapter()
    shared_proc = processor or DocumentAIProcessor(
        resolver=shared_resolver, tone_adapter=shared_tone
    )
    shared_sem = gpu_semaphore or asyncio.Semaphore(1)
    effective_docs_limit = max(
        1,
        int(os.environ.get("VAANISETU_DOCS_PER_MIN", str(DEFAULT_DOCS_PER_MIN_LIMIT))),
    )
    doc_rl = rate_limiter or SlidingWindowRateLimiter(
        max_requests=effective_docs_limit, window_seconds=60.0
    )

    def _guard_http(request: Request) -> None:
        origin = request.headers.get("origin")
        if origin and not shared_sec.is_origin_allowed(origin):
            raise HTTPException(status_code=403, detail=f"Forbidden HTTP Origin: {origin!r}")
        if not shared_sec.validate_http_key(request):
            raise HTTPException(status_code=401, detail="Invalid or missing S2S API key")
        client_ip = shared_sec.extract_client_ip(request)
        if not doc_rl.allow(client_ip):
            raise HTTPException(
                status_code=429,
                detail="Document AI rate limit exceeded (max 10 requests/min)",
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
                "docx",
                "xlsx",
                "pptx",
                "html",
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
                "vlm_routing_glm_ocr_paddle_vl",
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
            ],
            "schema_modes": list(SCHEMA_MODES),
        }

    def _parse_json_list_form(raw: str, field_name: str) -> list[dict[str, Any]] | None:
        cleaned = (raw or "").strip()
        if not cleaned:
            return None
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid JSON in {field_name}: {exc}"
            ) from exc
        if not isinstance(parsed, list):
            raise HTTPException(
                status_code=400, detail=f"{field_name} must be a JSON array"
            )
        return [item for item in parsed if isinstance(item, dict)]

    async def _read_upload_limited(upload: UploadFile) -> bytes:
        raw_bytes = await upload.read(MAX_DOC_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_DOC_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds {MAX_DOC_UPLOAD_BYTES // (1024 * 1024)} MB limit",
            )
        return raw_bytes

    @router.get("/templates")
    async def list_templates() -> dict[str, Any]:
        return {
            "templates": get_document_workflow_templates(),
            "bytes_stored_on_disk": 0,
            "dpdp_compliant": True,
        }

    @router.post("/process")
    async def process_document(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        target_lang: Annotated[str, Form()] = "hi",
        domain: Annotated[str, Form()] = "general",
        schema_mode: Annotated[str, Form()] = "auto",
        output_format: Annotated[str, Form()] = "all",
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = True,
        translate: Annotated[bool, Form()] = True,
        generate_audio: Annotated[bool, Form()] = False,
    ) -> dict[str, Any]:
        _guard_http(request)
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
            async with shared_sem:
                rt = await asyncio.to_thread(runtime_getter)
                if raw_bytes.startswith(b"PK\x03\x04") and fname.lower().endswith(".zip"):
                    zip_entries = await asyncio.to_thread(safe_extract_zip_entries, raw_bytes)
                    batch_items: list[dict[str, Any]] = []
                    for entry_name, entry_bytes in zip_entries:
                        sub_res = await asyncio.to_thread(
                            shared_proc.process_document,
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
                        )
                        batch_items.append(sub_res.to_dict(output_format=fmt_norm))
                    first = dict(batch_items[0])
                    first["filename"] = fname[:160]
                    first["detected_format"] = "zip"
                    first["page_count"] = sum(int(i.get("page_count", 1)) for i in batch_items)
                    first["redacted_count"] = sum(
                        int(i.get("redacted_count", 0)) for i in batch_items
                    )
                    first["markdown"] = "\n\n---\n\n".join(
                        f"## {i['filename']}\n\n{i.get('markdown', '')}" for i in batch_items
                    ).strip()
                    first["translated_markdown"] = "\n\n---\n\n".join(
                        f"## {i['filename']}\n\n{i.get('translated_markdown', '')}"
                        for i in batch_items
                    ).strip()
                    first["raw_text"] = "\n\n".join(
                        str(i.get("raw_text", "")) for i in batch_items
                    ).strip()
                    first["translated_text"] = "\n\n".join(
                        str(i.get("translated_text", "")) for i in batch_items
                    ).strip()
                    first["batch_count"] = len(batch_items)
                    first["batch_results"] = batch_items
                    return first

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
                )
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return result.to_dict(output_format=fmt_norm)

    @router.post("/extract")
    async def extract_document_fields(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        fields_schema: Annotated[str, Form()] = "",
        template_id: Annotated[str, Form()] = "",
        target_lang: Annotated[str, Form()] = "hi",
        domain: Annotated[str, Form()] = "general",
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = True,
    ) -> dict[str, Any]:
        _guard_http(request)
        raw_bytes = await _read_upload_limited(file)
        parsed_schema = _parse_json_list_form(fields_schema, "fields_schema")
        try:
            async with shared_sem:
                return await asyncio.to_thread(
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
                )
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/classify")
    async def classify_document(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        categories: Annotated[str, Form()] = "",
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = True,
    ) -> dict[str, Any]:
        _guard_http(request)
        raw_bytes = await _read_upload_limited(file)
        parsed_cats = _parse_json_list_form(categories, "categories")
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
            async with shared_sem:
                return await asyncio.to_thread(
                    classify_document_custom,
                    shared_proc,
                    data=raw_bytes,
                    filename=file.filename or "document.bin",
                    categories=cat_clean,
                    redact_pii=redact_pii,
                    page_range=page_range or None,
                )
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/split")
    async def split_document(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        categories: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = True,
    ) -> dict[str, Any]:
        _guard_http(request)
        raw_bytes = await _read_upload_limited(file)
        parsed_cats = _parse_json_list_form(categories, "categories")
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
            async with shared_sem:
                return await asyncio.to_thread(
                    split_document_bundle,
                    shared_proc,
                    data=raw_bytes,
                    filename=file.filename or "bundle.pdf",
                    categories=cat_clean,
                    redact_pii=redact_pii,
                )
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/translate-batch")
    async def translate_batch_endpoint(
        request: Request,
        file: Annotated[UploadFile | None, File()] = None,
        extracted_markdown: Annotated[str, Form()] = "",
        target_langs: Annotated[str, Form()] = '["hi"]',
        domain: Annotated[str, Form()] = "general",
        page_range: Annotated[str, Form()] = "",
        redact_pii: Annotated[bool, Form()] = True,
    ) -> dict[str, Any]:
        _guard_http(request)
        raw_bytes = await _read_upload_limited(file) if file is not None else None
        raw_langs = (target_langs or "").strip()
        parsed_langs: list[str]
        if raw_langs.startswith("["):
            try:
                loaded = json.loads(raw_langs)
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    status_code=400, detail=f"Invalid JSON in target_langs: {exc}"
                ) from exc
            if not isinstance(loaded, list):
                raise HTTPException(
                    status_code=400, detail="target_langs must be a JSON array or comma list"
                )
            parsed_langs = [str(item) for item in loaded]
        else:
            parsed_langs = [part.strip() for part in raw_langs.split(",") if part.strip()]

        try:
            async with shared_sem:
                rt = await asyncio.to_thread(runtime_getter)
                return await asyncio.to_thread(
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
        except DocumentValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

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
            raise HTTPException(status_code=400, detail=str(exc)) from exc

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
        _guard_http(request)
        try:
            async with shared_sem:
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
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/speak")
    async def speak_document(request: Request, payload: DocumentSpeakRequest) -> Response:
        _guard_http(request)
        try:
            match = shared_resolver.resolve(payload.target_lang)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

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
                "Cache-Control": "no-store",
            },
        )

    return router
