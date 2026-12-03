"""ASGI entrypoint for running VaaniSetu (वाणीसेतु · वाणीसेतुः) locally or on remote Colab GPU.

Copyright (c) 2026 Quantum Mind Network (https://www.quantummindnetwork.com)
Architected & Authored by Ankit Srivastava (ankit.srivastava@quantummindnetwork.com)
"""

from __future__ import annotations

import os
from pathlib import Path

from backend.api.ws_stream import build_default_runtime, create_app
from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.local_rtx_profile import (
    LicenseMode,
    RuntimeProfile,
    build_local_rtx_8gb_runtime,
    build_mock_runtime,
    parse_license_mode,
    parse_runtime_profile,
)


def _env_with_legacy(primary: str, legacy: str, default: str = "") -> str:
    val = os.environ.get(primary, "").strip()
    if val:
        return val
    legacy_val = os.environ.get(legacy, "").strip()
    return legacy_val or default


def resolve_models_dir_path(models_dir_env: str, drive_root: Path) -> Path:
    """Resolve mounted models path, supporting both /cache/models and /cache/models/models."""
    candidate = Path(models_dir_env) if models_dir_env else (drive_root / "models")
    nested = candidate / "models"
    if (
        not (candidate / "indic-transcribe-core").exists()
        and (nested / "indic-transcribe-core").exists()
    ):
        return nested
    return candidate


def create_configured_app():
    """Instantiate FastAPI app configured via environment variables."""
    drive_env = _env_with_legacy("VAANISETU_DRIVE_ROOT", "BHASHASETU_DRIVE_ROOT")
    if drive_env:
        drive_root = Path(drive_env)
    else:
        vaani_drive = Path("/content/drive/MyDrive/VaaniSetu_S2S")
        legacy_drive = Path("/content/drive/MyDrive/BhashaSetu_S2S")
        drive_root = (
            vaani_drive if vaani_drive.exists() or not legacy_drive.exists() else legacy_drive
        )
    models_dir_env = _env_with_legacy("VAANISETU_MODELS_DIR", "BHASHASETU_MODELS_DIR")
    models_dir = resolve_models_dir_path(models_dir_env, drive_root)
    mt_python_env = _env_with_legacy("VAANISETU_MT_PYTHON", "BHASHASETU_MT_PYTHON")
    mt_python = Path(mt_python_env) if mt_python_env else None
    device = _env_with_legacy("VAANISETU_DEVICE", "BHASHASETU_DEVICE", "auto")
    enable_punct = _env_with_legacy("VAANISETU_ENABLE_PUNCT", "BHASHASETU_ENABLE_PUNCT", "0") == "1"
    token_streaming = (
        _env_with_legacy("VAANISETU_TOKEN_STREAMING", "BHASHASETU_TOKEN_STREAMING", "1") == "1"
    )
    profile = parse_runtime_profile(os.environ.get("VAANISETU_PROFILE", "cloud_l4"))
    license_mode = parse_license_mode(os.environ.get("VAANISETU_LICENSE_MODE", "open"))
    resolver = HometownResolver()

    def _build_profile_runtime():
        if profile == RuntimeProfile.MOCK:
            return build_mock_runtime()
        if profile == RuntimeProfile.LOCAL_RTX_8GB:
            return build_local_rtx_8gb_runtime(
                cache_dir=os.environ.get("VAANISETU_CACHE_DIR"),
                license_mode=license_mode.value,
                device=device,
                resolver=resolver,
            )
        if license_mode == LicenseMode.COMMERCIAL_CLEAN:
            raise PermissionError(
                "VAANISETU_LICENSE_MODE=commercial_clean requires VAANISETU_PROFILE=local_rtx_8gb "
                "(MIT/Apache-2.0 stack); Bodhan Open Model v1.0 checkpoints are disabled."
            )
        return build_default_runtime(
            models_dir=models_dir if models_dir.exists() else None,
            mt_python=mt_python,
            device=device,
            enable_punctuator=enable_punct,
            token_streaming=token_streaming,
            resolver=resolver,
        )

    if (
        profile == RuntimeProfile.LOCAL_RTX_8GB
        and os.environ.get("VAANISETU_PREWARM", "").strip() == "1"
    ):
        pre_rt = _build_profile_runtime()
        _ = pre_rt.vad_factory()
        if hasattr(pre_rt.asr, "warmup"):
            pre_rt.asr.warmup()
        if hasattr(pre_rt.mt, "warmup"):
            pre_rt.mt.warmup()
        if hasattr(pre_rt.tts, "_ensure_loaded"):
            pre_rt.tts._ensure_loaded()
        return create_app(
            runtime=pre_rt,
            resolver=resolver,
        )

    return create_app(
        runtime_factory=_build_profile_runtime,
        resolver=resolver,
    )


app = create_configured_app()
