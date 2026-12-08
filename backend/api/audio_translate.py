"""REST multipart endpoint for asynchronous voice-note & shared-audio S2S translation."""

from __future__ import annotations

import asyncio
import base64
import threading
import time
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.audio_ingest import (
    MAX_AUDIO_UPLOAD_BYTES,
    AudioIngestError,
    decode_audio_bytes_to_pcm16,
    encode_pcm16_to_wav_bytes,
)
from backend.pipeline.interfaces import synthesize_stream_resilient
from backend.pipeline.register_agent import RegisterToneAdapter, normalize_indian_asr_text
from backend.security.guard import SecurityPolicy, SlidingWindowRateLimiter
from backend.security.ip_stealth import sanitize_public_error


def create_audio_translate_router(
    *,
    runtime_getter: Any,
    resolver: HometownResolver,
    security_policy: SecurityPolicy | None = None,
    tone_adapter: RegisterToneAdapter | None = None,
    gpu_semaphore: asyncio.Semaphore | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> APIRouter:
    """Create FastAPI router exposing POST /v1/s2s/translate-audio."""
    shared_sec = security_policy or SecurityPolicy()
    shared_tone = tone_adapter or RegisterToneAdapter()
    shared_sem = gpu_semaphore or asyncio.Semaphore(1)
    audio_rl = rate_limiter or SlidingWindowRateLimiter(
        max_requests=60, window_seconds=60.0
    )

    router = APIRouter(tags=["voice-note-s2s"])

    def _guard_http(request: Request) -> None:
        origin = request.headers.get("origin")
        if not shared_sec.is_origin_allowed(origin):
            raise HTTPException(
                status_code=403, detail=f"Forbidden HTTP Origin: {origin!r}"
            )
        key = shared_sec.extract_key_from_request(request)
        if not shared_sec.is_api_key_valid(key):
            raise HTTPException(
                status_code=401, detail="Invalid or missing S2S API key"
            )
        client_ip = shared_sec.extract_client_ip(request)
        if not audio_rl.allow(f"audio:{client_ip}"):
            raise HTTPException(status_code=429, detail="Rate limit exceeded")

    @router.post("/v1/s2s/translate-audio")
    async def translate_audio_note(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        target_lang: Annotated[str, Form()] = "hi",
        hometown: Annotated[str, Form()] = "",
        src_lang: Annotated[str, Form()] = "auto",
        speaker: Annotated[str, Form()] = "",
        tone: Annotated[str, Form()] = "natural",
        domain: Annotated[str, Form()] = "general",
        asr_mode: Annotated[str, Form()] = "transcribe",
        response_format: Annotated[str, Form()] = "json",
    ) -> Response:
        _guard_http(request)
        t0 = time.perf_counter()

        raw_bytes = await file.read(MAX_AUDIO_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_AUDIO_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Audio upload exceeds "
                    f"{MAX_AUDIO_UPLOAD_BYTES // (1024 * 1024)} MiB cap."
                ),
            )

        try:
            clip = decode_audio_bytes_to_pcm16(
                raw_bytes,
                content_type=file.content_type,
                filename=file.filename,
            )
        except AudioIngestError as exc:
            raise HTTPException(
                status_code=exc.status_code, detail=exc.detail
            ) from exc

        try:
            resolve_query = hometown.strip() or target_lang.strip() or "hi"
            target_match = resolver.resolve(resolve_query)
            tgt_info = target_match.language
            explicit_src = src_lang.strip().lower()
            explicit_src_info = (
                resolver.get_language(explicit_src)
                if explicit_src and explicit_src != "auto"
                else None
            )
            norm_tone = (
                "neutral" if tone.strip().lower() in {"", "friendly", "natural"} else tone
            )
            resolved_tone = shared_tone.parse_tone(norm_tone).value
            resolved_domain = shared_tone.parse_domain(domain).value
            resolved_asr_mode = shared_tone.parse_asr_mode(asr_mode).value
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

        req_speaker = speaker.strip().lower()
        if req_speaker in {"", "auto", "female"}:
            selected_speaker = tgt_info.female_voice
        elif req_speaker == "male":
            selected_speaker = tgt_info.male_voice
        else:
            selected_speaker = speaker.strip()
        runtime = runtime_getter()

        async with shared_sem:
            asr_res = await asyncio.to_thread(
                runtime.asr.transcribe_pcm16,
                clip.pcm16_bytes,
                sample_rate=clip.sample_rate,
                voiced_duration_sec=clip.duration_sec,
            )
            src_info = explicit_src_info or resolver.get_language(asr_res.lang)
            normalized_raw = normalize_indian_asr_text(
                asr_res.text.strip(),
                detected_lang=src_info.code,
                domain=resolved_domain,
            )
            asr_text = shared_tone.apply_asr_mode(
                normalized_raw, mode=resolved_asr_mode, domain=resolved_domain
            )

            mt_ms = 0.0
            tts_ms = 0.0
            translated_text = ""
            wav_bytes = b""

            if asr_text:
                punctuated = await asyncio.to_thread(
                    runtime.punctuator.restore, asr_text, src_info.code
                )
                mt_input = shared_tone.prepare_for_mt(
                    punctuated, tone=resolved_tone, domain=resolved_domain
                )
                mt_t0 = time.perf_counter()
                raw_mt = await asyncio.to_thread(
                    runtime.mt.translate,
                    mt_input,
                    src_info.flores_code,
                    tgt_info.flores_code,
                )
                translated_text = shared_tone.post_process_mt(
                    raw_mt, tgt_lang=tgt_info.code, tone=resolved_tone
                ).strip()
                mt_ms = round((time.perf_counter() - mt_t0) * 1000.0, 2)

                if translated_text:
                    tts_t0 = time.perf_counter()
                    cancel_evt = threading.Event()

                    def _collect_tts_pcm() -> bytes:
                        parts = [
                            chunk.pcm16_bytes
                            for chunk in synthesize_stream_resilient(
                                runtime.tts,
                                translated_text,
                                tgt_lang=tgt_info.code,
                                speaker=selected_speaker,
                                cancel_event=cancel_evt,
                            )
                            if chunk.pcm16_bytes
                        ]
                        return b"".join(parts)

                    pcm_out = await asyncio.to_thread(_collect_tts_pcm)
                    tts_ms = round((time.perf_counter() - tts_t0) * 1000.0, 2)
                    if pcm_out:
                        wav_bytes = encode_pcm16_to_wav_bytes(
                            pcm_out, sample_rate=runtime.tts.sample_rate
                        )

        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if response_format.strip().lower() == "wav":
            if not wav_bytes:
                wav_bytes = encode_pcm16_to_wav_bytes(
                    b"\x00" * 4800, sample_rate=runtime.tts.sample_rate
                )
            return Response(
                content=wav_bytes,
                media_type="audio/wav",
                headers={
                    "Content-Disposition": (
                        f'attachment; filename="vaanisetu_{tgt_info.code}.wav"'
                    ),
                    "X-Storage-Bytes-On-Disk": "0",
                    "X-VaaniSetu-Src-Lang": src_info.code,
                    "X-VaaniSetu-Tgt-Lang": tgt_info.code,
                },
            )

        payload = {
            "filename": file.filename or f"voice_note.{clip.detected_container}",
            "container": clip.detected_container,
            "duration_sec": clip.duration_sec,
            "src_lang": src_info.code,
            "src_flores": src_info.flores_code,
            "tgt_lang": tgt_info.code,
            "tgt_language_name": tgt_info.name,
            "tgt_flores": tgt_info.flores_code,
            "speaker": selected_speaker,
            "tone": resolved_tone,
            "domain": resolved_domain,
            "asr_mode": resolved_asr_mode,
            "asr_text": asr_text,
            "translated_text": translated_text,
            "mime": "audio/wav",
            "sample_rate": runtime.tts.sample_rate,
            "audio_b64": base64.b64encode(wav_bytes).decode("ascii")
            if wav_bytes
            else "",
            "asr_ms": round(float(asr_res.asr_ms), 2),
            "mt_ms": mt_ms,
            "tts_ms": tts_ms,
            "total_ms": total_ms,
            "storage_bytes_on_disk": 0,
        }
        return JSONResponse(
            content=payload,
            headers={"X-Storage-Bytes-On-Disk": "0"},
        )

    return router
