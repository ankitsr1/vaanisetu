"""Content Studio & Live Own-Model Playground router (/api/v1/studio/*)."""

from __future__ import annotations

import asyncio
import base64
import json
import threading
import time
import uuid
from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway
from backend.pipeline.audio_ingest import (
    MAX_AUDIO_UPLOAD_BYTES,
    AudioIngestError,
    decode_audio_bytes_to_pcm16,
    encode_pcm16_to_wav_bytes,
)
from backend.pipeline.register_agent import (
    ASRMode,
    RegisterToneAdapter,
    transliterate_indic_to_latin,
)
from backend.security.guard import (
    AdaptiveTokenBucketRateLimiter,
    SecurityPolicy,
    SlidingWindowRateLimiter,
    TokenBucketPolicy,
)
from backend.storage.sqlite_store import VaaniStateStore

MAX_STUDIO_TTS_CHARS = 1000
MAX_CLONE_DURATION_SEC = 15.0


class StudioTtsPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=MAX_STUDIO_TTS_CHARS)
    target_lang: str = Field(default="hi", min_length=2, max_length=24)
    voice_persona: str = Field(default="auto", max_length=32)
    pace: float = Field(default=1.0, ge=0.75, le=1.35)
    pitch: float = Field(default=0.0, ge=-0.5, le=0.5)
    response_format: str = Field(default="json", max_length=12)


class StudioTextTranslateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=4000)
    src_lang: str = Field(default="en", min_length=2, max_length=24)
    target_lang: str = Field(default="hi", min_length=2, max_length=24)
    mode: str = Field(default="translate", max_length=24)
    domain: str = Field(default="general", max_length=24)
    tone: str = Field(default="neutral", max_length=24)


class DubLineRequest(BaseModel):
    """Per-block dubbing line editor request for regenerating individual speaker tracks."""

    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(default="line_1", min_length=1, max_length=64)
    text: str = Field(..., min_length=1, max_length=MAX_STUDIO_TTS_CHARS)
    src_lang: str = Field(default="en", min_length=2, max_length=24)
    target_lang: str = Field(default="ta", min_length=2, max_length=24)
    voice_persona: str = Field(default="charvi", max_length=32)
    pace: float = Field(default=1.0, ge=0.75, le=1.35)
    pitch: float = Field(default=0.0, ge=-0.5, le=0.5)
    tone: str = Field(default="neutral", max_length=24)
    domain: str = Field(default="general", max_length=24)
    cache_bypass: bool = Field(default=False)


def _apply_pace_and_pitch(pcm16_bytes: bytes, *, pace: float = 1.0, pitch: float = 0.0) -> bytes:
    """Apply O(N) deterministic pitch shift + pace warp cleanly in RAM."""
    need_pace = abs(pace - 1.0) >= 0.03
    need_pitch = abs(pitch) >= 0.03
    if not pcm16_bytes or (not need_pace and not need_pitch):
        return pcm16_bytes
    arr = np.frombuffer(pcm16_bytes, dtype="<i2").astype(np.float32)
    if arr.size < 4:
        return pcm16_bytes

    signal = arr
    if need_pitch and arr.size >= 1024:
        n_fft = 1024
        hop_a = 256
        hop_s = max(64, int(round(hop_a * (2.0**pitch))))
        scale = hop_s / hop_a
        win = np.hanning(n_fft).astype(np.float32)
        pad = np.pad(arr, (n_fft // 2, n_fft))
        steps = np.arange(0, arr.size, hop_a)
        idx = steps[:, None] + np.arange(n_fft)[None, :]
        stft = np.fft.rfft(pad[idx] * win, axis=1)
        omega = 2.0 * np.pi * np.arange(stft.shape[1]) * hop_a / n_fft
        ph = np.angle(stft)
        dph = (np.diff(ph, axis=0, prepend=ph[:1]) - omega[None, :] + np.pi) % (2.0 * np.pi) - np.pi
        tf = omega[None, :] + dph
        tf[0] = 0.0
        oph = ph[:1] + np.cumsum(tf * scale, axis=0)
        frames = (np.fft.irfft(np.abs(stft) * np.exp(1j * oph), n=n_fft, axis=1) * win).astype(
            np.float32
        )
        out_len = (len(steps) - 1) * hop_s + n_fft
        y = np.zeros(out_len, dtype=np.float64)
        norm = np.zeros(out_len, dtype=np.float64)
        dest = (np.arange(len(steps))[:, None] * hop_s) + np.arange(n_fft)[None, :]
        np.add.at(y, dest, frames)
        np.add.at(norm, dest, np.broadcast_to(win**2, dest.shape))
        end = min(out_len, n_fft // 2 + int(round(arr.size * scale)))
        if end > n_fft // 2 + 2:
            signal = (y[n_fft // 2 : end] / np.maximum(norm[n_fft // 2 : end], 1e-4)).astype(
                np.float32
            )

    target_len = max(2, int(round(arr.size / pace))) if need_pace else arr.size
    if signal.size != target_len:
        x_old = np.linspace(0.0, 1.0, num=signal.size, dtype=np.float32)
        x_new = np.linspace(0.0, 1.0, num=target_len, dtype=np.float32)
        signal = np.interp(x_new, x_old, signal)
    return np.clip(signal, -32768, 32767).astype("<i2").tobytes()


def create_content_studio_router(
    *,
    gateway: InferenceGateway,
    resolver: HometownResolver,
    security_policy: SecurityPolicy | None = None,
    tone_adapter: RegisterToneAdapter | None = None,
    gpu_semaphore: asyncio.Semaphore | None = None,
    rate_limiter: SlidingWindowRateLimiter | AdaptiveTokenBucketRateLimiter | None = None,
    state_store: VaaniStateStore | None = None,
) -> APIRouter:
    """Expose Content Studio voice preview, transliteration, clone profiles & dubbing."""
    shared_sec = security_policy or SecurityPolicy()
    shared_tone = tone_adapter or RegisterToneAdapter()
    shared_sem = gpu_semaphore or asyncio.Semaphore(1)
    studio_rl: SlidingWindowRateLimiter | AdaptiveTokenBucketRateLimiter = (
        rate_limiter
        or AdaptiveTokenBucketRateLimiter(
            policies={
                "lightweight_tts": TokenBucketPolicy(capacity=120.0, refill_per_sec=2.0),
                "studio_translate": TokenBucketPolicy(capacity=120.0, refill_per_sec=2.0),
            }
        )
    )
    clone_lock = threading.Lock()
    clone_profiles: dict[str, dict[str, Any]] = {}
    if state_store is not None:
        for row in state_store.list_clone_profiles():
            clone_profiles[row["profile_id"]] = row

    router = APIRouter(prefix="/api/v1/studio", tags=["content-studio"])

    def _guard(request: Request, *, route_class: str = "studio_translate") -> None:
        origin = request.headers.get("origin")
        if origin and not shared_sec.is_origin_allowed(origin):
            raise HTTPException(status_code=403, detail=f"Forbidden HTTP Origin: {origin!r}")
        if not shared_sec.validate_http_key(request):
            raise HTTPException(status_code=401, detail="Invalid or missing S2S API key")
        client_ip = shared_sec.extract_client_ip(request)
        if isinstance(studio_rl, AdaptiveTokenBucketRateLimiter):
            allowed = studio_rl.allow(f"studio:{client_ip}", route_class=route_class)
        else:
            allowed = studio_rl.allow(f"studio:{client_ip}")
        if not allowed:
            raise HTTPException(status_code=429, detail="Content Studio rate limit exceeded")

    @router.get("/voices")
    async def list_voices(request: Request) -> dict[str, Any]:
        _guard(request)
        personas = [
            {
                "id": "charvi",
                "name": "Charvi",
                "gender": "female",
                "style": "Warm Neural Conversational",
            },
            {
                "id": "satvik",
                "name": "Satvik",
                "gender": "male",
                "style": "Clear Broadcast Neutral",
            },
            {"id": "arjun", "name": "Arjun", "gender": "male", "style": "Calm Clinical & Support"},
            {"id": "meera", "name": "Meera", "gender": "female", "style": "Polite Concierge"},
            {"id": "dev", "name": "Dev", "gender": "male", "style": "Crisp Logistics / Fintech"},
        ]
        regional = [
            {
                "code": lang.code,
                "name": lang.name,
                "native_name": lang.native_name,
                "female_voice": lang.female_voice,
                "male_voice": lang.male_voice,
                "tier": lang.tier,
            }
            for lang in resolver.list_languages()
        ]
        with clone_lock:
            cloned = list(clone_profiles.values())
        return {
            "brand": "VaaniSetu Content Studio",
            "sovereign_own_models": True,
            "personas": personas,
            "languages": regional,
            "cloned_profiles": cloned,
            "bytes_stored_on_disk": 0,
        }

    @router.post("/tts-preview")
    async def tts_preview(request: Request, payload: StudioTtsPreviewRequest) -> Response:
        _guard(request)
        try:
            tgt = resolver.resolve(payload.target_lang).language
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        speaker = (
            "male"
            if payload.voice_persona.strip().lower() in {"satvik", "arjun", "dev"}
            else "female"
        )
        t0 = time.perf_counter()
        async with shared_sem:
            pcm16, sr, tts_ms = await asyncio.to_thread(
                gateway.synthesize_pcm16,
                payload.text.strip(),
                tgt_lang=tgt.code,
                speaker=speaker,
            )
        paced_pcm = _apply_pace_and_pitch(pcm16, pace=payload.pace, pitch=payload.pitch)
        wav_bytes = encode_pcm16_to_wav_bytes(paced_pcm, sample_rate=sr)
        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        if payload.response_format.strip().lower() == "wav":
            return Response(
                content=wav_bytes,
                media_type="audio/wav",
                headers={
                    "X-VaaniSetu-Disk-Audio": "0",
                    "X-Latency-Ms": str(total_ms),
                    "Cache-Control": "no-store",
                },
            )
        return Response(
            content=json.dumps(
                {
                    "target_lang": tgt.code,
                    "persona": payload.voice_persona,
                    "sample_rate_hz": sr,
                    "tts_ms": tts_ms,
                    "bytes_stored_on_disk": 0,
                    "audio_wav_b64": base64.b64encode(wav_bytes).decode("ascii"),
                }
            ),
            media_type="application/json",
            headers={"X-VaaniSetu-Disk-Audio": "0", "Cache-Control": "no-store"},
        )

    @router.post("/translate-text")
    async def translate_studio_text(
        request: Request, payload: StudioTextTranslateRequest
    ) -> dict[str, Any]:
        _guard(request)
        t0 = time.perf_counter()
        try:
            src = resolver.resolve(payload.src_lang).language
            tgt = resolver.resolve(payload.target_lang).language
            parsed_domain = shared_tone.parse_domain(payload.domain).value
            parsed_tone = shared_tone.parse_tone(payload.tone).value
            mode = payload.mode.strip().lower()
            if mode not in {"translate", "translit", "codemix"}:
                raise ValueError("mode must be translate, translit, or codemix")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cleaned = shared_tone.prepare_for_mt(
            payload.text.strip(), tone=parsed_tone, domain=parsed_domain
        )
        if mode == "translit":
            has_indic = any("\u0900" <= ch <= "\u0d7f" for ch in cleaned)
            if not has_indic and tgt.code != "en":
                raw_tx, mt_ms = await asyncio.to_thread(
                    gateway.translate_text,
                    cleaned,
                    src_flores=src.flores_code,
                    tgt_flores=tgt.flores_code,
                )
                output = transliterate_indic_to_latin(raw_tx)
            else:
                output = transliterate_indic_to_latin(cleaned)
                mt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        elif mode == "codemix":
            raw_tx, mt_ms = await asyncio.to_thread(
                gateway.translate_text,
                cleaned,
                src_flores=src.flores_code,
                tgt_flores=tgt.flores_code,
            )
            output = shared_tone.normalize_glossary(raw_tx, domain=parsed_domain)
        else:
            raw_tx, mt_ms = await asyncio.to_thread(
                gateway.translate_text,
                cleaned,
                src_flores=src.flores_code,
                tgt_flores=tgt.flores_code,
            )
            output = shared_tone.post_process_mt(raw_tx, tgt_lang=tgt.code, tone=parsed_tone)

        return {
            "mode": mode,
            "src_lang": src.code,
            "target_lang": tgt.code,
            "target_language_name": tgt.name,
            "input_text": payload.text.strip(),
            "output_text": output,
            "latin_transliteration": transliterate_indic_to_latin(output),
            "mt_ms": mt_ms,
            "bytes_stored_on_disk": 0,
            "sovereign_own_models": True,
        }

    @router.post("/voice-clone-profile")
    async def register_voice_clone_profile(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        profile_name: Annotated[str, Form()] = "Custom Speaker",
        target_lang: Annotated[str, Form()] = "hi",
        dpdp_consent_confirmed: Annotated[bool, Form()] = False,
    ) -> dict[str, Any]:
        _guard(request)
        if not dpdp_consent_confirmed:
            raise HTTPException(
                status_code=400,
                detail="Explicit DPDP speaker consent (dpdp_consent_confirmed=true) is required.",
            )
        raw = await file.read(MAX_AUDIO_UPLOAD_BYTES + 1)
        if len(raw) > MAX_AUDIO_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Reference audio exceeds 10 MiB limit")
        try:
            clip = decode_audio_bytes_to_pcm16(
                raw, content_type=file.content_type, filename=file.filename
            )
            tgt = resolver.resolve(target_lang).language
        except (AudioIngestError, ValueError) as exc:
            status = getattr(exc, "status_code", 400)
            detail = getattr(exc, "detail", str(exc))
            raise HTTPException(status_code=status, detail=detail) from exc

        if clip.duration_sec > MAX_CLONE_DURATION_SEC:
            raise HTTPException(
                status_code=400,
                detail=f"Voice clone reference clip must be <= {int(MAX_CLONE_DURATION_SEC)}s",
            )
        samples = np.frombuffer(clip.pcm16_bytes, dtype="<i2").astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(samples**2))) if samples.size else 0.0
        profile_id = f"clone_{uuid.uuid4().hex[:8]}"
        entry = {
            "profile_id": profile_id,
            "profile_name": profile_name.strip()[:48] or "Custom Speaker",
            "target_lang": tgt.code,
            "duration_sec": round(clip.duration_sec, 2),
            "acoustic_rms": round(rms, 4),
            "dpdp_consent_confirmed": True,
            "raw_audio_retained": False,
            "bytes_stored_on_disk": 0,
        }
        with clone_lock:
            clone_profiles[profile_id] = entry
        if state_store is not None:
            state_store.save_clone_profile(entry)
        return entry

    @router.post("/dub-line")
    async def dub_single_line(request: Request, payload: DubLineRequest) -> dict[str, Any]:
        """Translate & synthesize a single editable dubbing block cleanly in RAM."""
        _guard(request)
        try:
            src = resolver.resolve(payload.src_lang).language
            tgt = resolver.resolve(payload.target_lang).language
            parsed_domain = shared_tone.parse_domain(payload.domain).value
            parsed_tone = shared_tone.parse_tone(payload.tone).value
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        speaker = (
            "male"
            if payload.voice_persona.strip().lower() in {"satvik", "arjun", "dev"}
            else "female"
        )
        t0 = time.perf_counter()
        cleaned = shared_tone.prepare_for_mt(
            payload.text.strip(), tone=parsed_tone, domain=parsed_domain
        )
        async with shared_sem:
            raw_tx, mt_ms = await asyncio.to_thread(
                gateway.translate_text,
                cleaned,
                src_flores=src.flores_code,
                tgt_flores=tgt.flores_code,
                cache_bypass=payload.cache_bypass,
            )
            tx_text = shared_tone.post_process_mt(raw_tx, tgt_lang=tgt.code, tone=parsed_tone)
            pcm16, sr, tts_ms = await asyncio.to_thread(
                gateway.synthesize_pcm16,
                tx_text,
                tgt_lang=tgt.code,
                speaker=speaker,
                cache_bypass=payload.cache_bypass,
            )
        paced = _apply_pace_and_pitch(pcm16, pace=payload.pace, pitch=payload.pitch)
        wav_bytes = encode_pcm16_to_wav_bytes(paced, sample_rate=sr)
        return {
            "block_id": payload.block_id,
            "src_lang": src.code,
            "target_lang": tgt.code,
            "voice_persona": payload.voice_persona,
            "source_text": payload.text.strip(),
            "translated_text": tx_text,
            "mt_ms": mt_ms,
            "tts_ms": tts_ms,
            "total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "sample_rate_hz": sr,
            "bytes_stored_on_disk": 0,
            "audio_wav_b64": base64.b64encode(wav_bytes).decode("ascii"),
        }

    @router.post("/dub-audio")
    async def dub_audio_clip(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        target_lang: Annotated[str, Form()] = "ta",
        pace: Annotated[float, Form()] = 1.0,
        tone: Annotated[str, Form()] = "natural",
        domain: Annotated[str, Form()] = "general",
    ) -> dict[str, Any]:
        _guard(request)
        if pace < 0.75 or pace > 1.35:
            raise HTTPException(status_code=400, detail="pace must be within 0.75..1.35")
        raw = await file.read(MAX_AUDIO_UPLOAD_BYTES + 1)
        if len(raw) > MAX_AUDIO_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Dubbing audio exceeds 10 MiB limit")
        try:
            clip = decode_audio_bytes_to_pcm16(
                raw, content_type=file.content_type, filename=file.filename
            )
            tgt = resolver.resolve(target_lang).language
            parsed_domain = shared_tone.parse_domain(domain).value
            parsed_tone = shared_tone.parse_tone(tone).value
        except (AudioIngestError, ValueError) as exc:
            status = getattr(exc, "status_code", 400)
            detail = getattr(exc, "detail", str(exc))
            raise HTTPException(status_code=status, detail=detail) from exc

        t0 = time.perf_counter()
        rt = gateway.runtime_getter()
        async with shared_sem:
            asr_res = await asyncio.to_thread(
                rt.asr.transcribe_pcm16,
                clip.pcm16_bytes,
                sample_rate=clip.sample_rate,
                voiced_duration_sec=clip.duration_sec,
            )
            src = resolver.get_language(asr_res.lang)
            norm = shared_tone.prepare_for_mt(
                asr_res.text.strip(), tone=parsed_tone, domain=parsed_domain
            )
            raw_tx, mt_ms = await asyncio.to_thread(
                gateway.translate_text,
                norm,
                src_flores=src.flores_code,
                tgt_flores=tgt.flores_code,
            )
            tx_text = shared_tone.post_process_mt(raw_tx, tgt_lang=tgt.code, tone=parsed_tone)
            pcm16, sr, tts_ms = await asyncio.to_thread(
                gateway.synthesize_pcm16,
                tx_text,
                tgt_lang=tgt.code,
                speaker=tgt.female_voice,
            )
        paced = _apply_pace_and_pitch(pcm16, pace=pace, pitch=0.0)
        wav_bytes = encode_pcm16_to_wav_bytes(paced, sample_rate=sr)
        return {
            "src_lang": src.code,
            "target_lang": tgt.code,
            "transcript": asr_res.text,
            "translated_text": tx_text,
            "asr_mode": ASRMode.TRANSLATE.value,
            "asr_ms": asr_res.asr_ms,
            "mt_ms": mt_ms,
            "tts_ms": tts_ms,
            "total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "sample_rate_hz": sr,
            "storage_bytes_on_disk": 0,
            "audio_wav_b64": base64.b64encode(wav_bytes).decode("ascii"),
        }

    return router
