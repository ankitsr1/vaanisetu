"""Modal Serverless NVIDIA L4 GPU deployment for VaaniSetu (वाणीसेतु · वाणीसेतुः).

Provides scale-to-zero L4 (24 GB VRAM, bfloat16 tensor cores) FastAPI + WebSocket
streaming inference backed by a persistent Modal Volume (`/cache/models`) so weights
cache once across cold starts.

Deploy once from repository root (`d:\\Projects\\Speechtospeech`):
  modal setup
  modal secret create vaanisetu-hf-secret HF_TOKEN=hf_...
  modal deploy deploy/modal_app.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import modal

APP_NAME = "vaanisetu-s2s"
MODEL_VOLUME_NAME = "vaanisetu-model-cache"
HF_SECRET_NAME = "vaanisetu-hf-secret"
CACHE_MOUNT_PATH = "/cache/models"
APP_REMOTE_DIR = "/app"
ISOLATED_MT_PYTHON = "/opt/venvs/mt_it2/bin/python"

ALLOWED_WEB_ORIGINS = (
    "https://vaanisetu.pages.dev,"
    "https://bhashasetu-s2s.pages.dev,"
    "https://www.quantummindnetwork.com,"
    "http://localhost:8080,"
    "http://127.0.0.1:8080"
)

REPO_ROOT = Path(__file__).resolve().parents[1]

app = modal.App(APP_NAME)
model_volume = modal.Volume.from_name(MODEL_VOLUME_NAME, create_if_missing=True)
hf_secret = modal.Secret.from_name(HF_SECRET_NAME)

vaanisetu_image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04", add_python="3.11")
    .apt_install(
        "build-essential",
        "ffmpeg",
        "libsndfile1",
        "git",
        "curl",
        "ca-certificates",
    )
    .pip_install(
        "uv>=0.5.0",
        "torch>=2.5.0,<2.10",
        "torchaudio>=2.5.0,<2.10",
        "fastapi>=0.115.0",
        "uvicorn[standard]>=0.32.0",
        "websockets>=13.0",
        "pydantic>=2.9.0",
        "numpy>=1.26.4,<2.0.0",
        "scipy>=1.13.0",
        "soundfile>=0.12.1",
        "librosa>=0.10.2",
        "huggingface-hub>=0.26.0",
        "python-dotenv>=1.0.1",
        "transformers>=5.0.0",
        "accelerate>=0.34.0",
        "silero-vad>=5.1.2",
        "snac>=1.2.1",
        "sentencepiece>=0.2.0",
        "sacremoses>=0.1.1",
        "pyyaml>=6.0",
        "einops>=0.8.0",
        "protobuf>=4.25.0",
    )
    .run_commands(
        "uv venv /opt/venvs/mt_it2 --python python3.11",
        "uv pip install --python /opt/venvs/mt_it2/bin/python "
        "'torch>=2.5.0,<2.10' 'transformers==4.46.3' 'huggingface-hub>=0.26.0' "
        "'sentencepiece>=0.2.0' 'sacremoses>=0.1.1' 'sacrebleu' 'indic-nlp-library-itt' "
        "'cython>=3.0.0' 'setuptools' 'wheel'",
        "uv pip install --python /opt/venvs/mt_it2/bin/python --no-build-isolation "
        "'transformers==4.46.3' 'IndicTransToolkit>=1.0.2'",
    )
    .env(
        {
            "PYTHONPATH": APP_REMOTE_DIR,
            "PYTHONUNBUFFERED": "1",
            "HF_HOME": f"{CACHE_MOUNT_PATH}/hf_cache",
            "HF_HUB_CACHE": f"{CACHE_MOUNT_PATH}/hf_cache/hub",
            "HF_DATASETS_CACHE": f"{CACHE_MOUNT_PATH}/hf_cache/datasets",
            "TORCH_HOME": f"{CACHE_MOUNT_PATH}/torch",
            "VAANISETU_MODELS_DIR": CACHE_MOUNT_PATH,
            "VAANISETU_MT_PYTHON": ISOLATED_MT_PYTHON,
            "VAANISETU_DEVICE": "cuda",
            "VAANISETU_TOKEN_STREAMING": "1",
            "ALLOWED_ORIGINS": ALLOWED_WEB_ORIGINS,
        }
    )
    .add_local_dir(str(REPO_ROOT / "backend"), remote_path=f"{APP_REMOTE_DIR}/backend")
    .add_local_dir(str(REPO_ROOT / "data"), remote_path=f"{APP_REMOTE_DIR}/data")
    .add_local_dir(str(REPO_ROOT / "edge_export"), remote_path=f"{APP_REMOTE_DIR}/edge_export")
    .add_local_dir(str(REPO_ROOT / "benchmarks"), remote_path=f"{APP_REMOTE_DIR}/benchmarks")
    .add_local_dir(str(REPO_ROOT / "scripts"), remote_path=f"{APP_REMOTE_DIR}/scripts")
    .add_local_file(
        str(REPO_ROOT / "pyproject.toml"), remote_path=f"{APP_REMOTE_DIR}/pyproject.toml"
    )
    .add_local_file(str(REPO_ROOT / "LICENSE"), remote_path=f"{APP_REMOTE_DIR}/LICENSE")
    .add_local_file(str(REPO_ROOT / "NOTICE"), remote_path=f"{APP_REMOTE_DIR}/NOTICE")
    .add_local_file(str(REPO_ROOT / "README.md"), remote_path=f"{APP_REMOTE_DIR}/README.md")
)


def _configure_cache_env() -> None:
    """Pin HF & Torch caches onto the persistent Modal Volume before ML imports."""
    os.environ["HF_HOME"] = f"{CACHE_MOUNT_PATH}/hf_cache"
    os.environ["HF_HUB_CACHE"] = f"{CACHE_MOUNT_PATH}/hf_cache/hub"
    os.environ["HF_DATASETS_CACHE"] = f"{CACHE_MOUNT_PATH}/hf_cache/datasets"
    os.environ["TORCH_HOME"] = f"{CACHE_MOUNT_PATH}/torch"
    os.environ.setdefault("ALLOWED_ORIGINS", ALLOWED_WEB_ORIGINS)
    for subdir in ("hf_cache/hub", "hf_cache/datasets", "torch"):
        Path(CACHE_MOUNT_PATH, subdir).mkdir(parents=True, exist_ok=True)
    if APP_REMOTE_DIR not in sys.path:
        sys.path.insert(0, APP_REMOTE_DIR)


@app.cls(
    image=vaanisetu_image,
    gpu="L4",
    memory=24576,
    scaledown_window=120,
    startup_timeout=600,
    timeout=600,
    volumes={CACHE_MOUNT_PATH: model_volume},
    secrets=[hf_secret],
)
class VaaniSetuL4Service:
    """Scale-to-zero L4 GPU FastAPI + WebSocket streaming service."""

    @modal.enter()
    def warm_runtime(self) -> None:
        """Load ASR, isolated IndicTrans2 MT, and bfloat16 Indic-Speak into L4 VRAM."""
        _configure_cache_env()

        from backend.api.ws_stream import build_default_runtime  # noqa: PLC0415
        from backend.core.hometown_resolver import HometownResolver  # noqa: PLC0415

        self.resolver = HometownResolver()
        self.runtime = build_default_runtime(
            models_dir=Path(CACHE_MOUNT_PATH),
            mt_python=Path(ISOLATED_MT_PYTHON),
            device="cuda",
            token_streaming=True,
            resolver=self.resolver,
        )

        # Pre-warm primary stages on L4 (24 GB VRAM) and persist newly downloaded snapshots.
        self.runtime.asr._ensure_loaded()
        self.runtime.mt.translate("नमस्ते", "hin_Deva", "tam_Taml")
        self.runtime.tts._ensure_loaded()
        model_volume.commit()

    @modal.asgi_app(label="vaanisetu-s2s")
    def web(self) -> Any:
        """Expose permanent HTTPS + WSS ASGI entrypoint (`https://<workspace>--vaanisetu-s2s.modal.run`)."""
        _configure_cache_env()
        from backend.api.ws_stream import create_app  # noqa: PLC0415

        return create_app(runtime=self.runtime, resolver=self.resolver)
