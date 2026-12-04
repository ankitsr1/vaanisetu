"""Hardened FastAPI router for VaaniSetu Document AI (/v1/documents/*)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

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
)
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.security.guard import SecurityPolicy, SlidingWindowRateLimiter

DEFAULT_DOCS_PER_MIN_LIMIT = 10
MAX_EXPORT_TEXT_CHARS = 120_000


class DocumentSpeakRequest(BaseModel):
    """Validated payload for synthesizing extracted/translated document text aloud."""

    text: str = Field(..., min_length=1, max_length=MAX_SPEAK_CHARS)
    target_lang: str = Field(default="hi", min_length=2, max_length=24)
    speaker: str = Field(default="auto", max_length=40)


class DocumentExportRequest(BaseModel):
    """Validated stateless export request generating DOCX / print-HTML / MD / JSON / CSV."""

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


class DocumentQARequest(BaseModel):
    """Validated stateless Ask-This-Document question request (with optional 24 kHz voice)."""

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
    doc_rl = rate_limiter or SlidingWindowRateLimiter(
        max_requests=DEFAULT_DOCS_PER_MIN_LIMIT, window_seconds=60.0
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
            ],
            "max_upload_bytes": MAX_DOC_UPLOAD_BYTES,
            "max_pages": MAX_DOC_PAGES,
            "max_speak_chars": MAX_SPEAK_CHARS,
            "languages": len(shared_resolver.list_languages()),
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

    @router.post("/process")
    async def process_document(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        target_lang: Annotated[str, Form()] = "hi",
        domain: Annotated[str, Form()] = "general",
        schema_mode: Annotated[str, Form()] = "auto",
        output_format: Annotated[str, Form()] = "all",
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
        raw_bytes = await file.read(MAX_DOC_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_DOC_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds {MAX_DOC_UPLOAD_BYTES // (1024 * 1024)} MB limit",
            )

        try:
            async with shared_sem:
                rt = await asyncio.to_thread(runtime_getter)
                result = await asyncio.to_thread(
                    shared_proc.process_document,
                    data=raw_bytes,
                    filename=file.filename or "upload.bin",
                    target_lang=target_lang,
                    domain=domain,
                    schema_mode=schema_mode,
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
