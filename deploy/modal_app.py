"""Modal Serverless NVIDIA L4 GPU deployment for VaaniSetu (वाणीसेतु · वाणीसेतुः).

Provides 24/7 scale-to-zero NVIDIA L4 (24 GB VRAM) FastAPI + WebSocket S2S
streaming + 4-stage Multimodal Document AI (`PyMuPDF` + `RapidOCR` + Ollama
`glm-ocr:q8_0` VLM + `24 kHz` voice read-aloud) backed by a persistent Modal
Volume (`/cache/models`) so weights cache once across cold starts.

Deploy once from repository root (`d:\\Projects\\Speechtospeech`):
  python -m modal setup
  python -m modal secret create vaanisetu-hf-secret HF_TOKEN=hf_...
  python -m modal deploy deploy/modal_app.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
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
        "espeak-ng",
        "git",
        "curl",
        "ca-certificates",
        "zstd",
        "pciutils",
    )
    .pip_install(
        "uv>=0.5.0",
        "torch>=2.5.0,<2.10",
        "torchaudio>=2.5.0,<2.10",
        "fastapi>=0.115.0",
        "uvicorn[standard]>=0.32.0",
        "websockets>=13.0",
        "pydantic>=2.9.0",
        "httpx>=0.28.0",
        "python-multipart>=0.0.12",
        "numpy>=1.26.4,<2.0.0",
        "scipy>=1.13.0",
        "soundfile>=0.12.1",
        "librosa>=0.10.2",
        "pillow>=10.4.0",
        "opencv-python-headless>=4.10.0,<4.12",
        "pymupdf>=1.24.0",
        "pypdf>=5.0.0",
        "rapidocr-onnxruntime>=1.4.0",
        "python-docx>=1.1.2",
        "openpyxl>=3.1.5",
        "python-pptx>=1.0.2",
        "huggingface-hub>=0.26.0",
        "python-dotenv>=1.0.1",
        "transformers>=5.0.0",
        "accelerate>=0.34.0",
        "safetensors>=0.4.5",
        "silero-vad>=5.1.2",
        "snac>=1.2.1",
        "sherpa-onnx>=1.10.28",
        "ctranslate2>=4.5.0",
        "onnxruntime-gpu>=1.19.0,<1.22",
        "misaki[en]>=0.9.4",
        "espeakng-loader>=0.2.4",
        "phonemizer-fork>=3.3.2",
        "spacy>=3.8",
        "num2words>=0.5",
        "sentencepiece>=0.2.0",
        "sacremoses>=0.1.1",
        "pyyaml>=6.0",
        "einops>=0.8.0",
        "protobuf>=4.25.0",
    )
    .run_commands(
        "python -m spacy download en_core_web_sm",
        "curl -fsSL https://ollama.com/install.sh | sh",
        "uv venv /opt/venvs/mt_it2 --python python3.11",
        "uv pip install --python /opt/venvs/mt_it2/bin/python "
        "'torch>=2.5.0,<2.10' 'transformers==4.46.3' 'huggingface-hub>=0.26.0' "
        "'sentencepiece>=0.2.0' 'sacremoses>=0.1.1' 'sacrebleu' 'indic-nlp-library-itt' "
        "'cython>=3.0.0' 'setuptools' 'wheel'",
        "uv pip install --python /opt/venvs/mt_it2/bin/python --no-build-isolation "
        "'transformers==4.46.3' 'IndicTransToolkit>=1.0.2'",
    )
    .run_commands(
        "uv pip install --system --no-build-isolation "
        "'numpy>=1.26.4,<2.0.0' 'cython>=3.0.0' 'setuptools' 'wheel' "
        "'sacrebleu' 'indic-nlp-library-itt' 'morfessor' 'pandas<3.0' "
        "'sphinx' 'sphinx-argparse' 'sphinx-rtd-theme'",
        "uv pip install --system --no-deps --no-build-isolation 'IndicTransToolkit>=1.0.2'",
    )
    .env(
        {
            "PYTHONPATH": APP_REMOTE_DIR,
            "PYTHONUNBUFFERED": "1",
            "HF_HOME": f"{CACHE_MOUNT_PATH}/hf_cache",
            "HF_HUB_CACHE": f"{CACHE_MOUNT_PATH}/hf_cache/hub",
            "HF_DATASETS_CACHE": f"{CACHE_MOUNT_PATH}/hf_cache/datasets",
            "TORCH_HOME": f"{CACHE_MOUNT_PATH}/torch",
            "OLLAMA_MODELS": f"{CACHE_MOUNT_PATH}/ollama",
            "VAANISETU_CACHE_DIR": CACHE_MOUNT_PATH,
            "VAANISETU_MODELS_DIR": CACHE_MOUNT_PATH,
            "VAANISETU_MT_PYTHON": ISOLATED_MT_PYTHON,
            "VAANISETU_PROFILE": "local_rtx_8gb",
            "VAANISETU_LICENSE_MODE": "commercial_clean",
            "VAANISETU_DEVICE": "auto",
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


_USE_CPU_ONLY = os.environ.get("VAANISETU_MODAL_NO_GPU", "").strip() == "1"


def _configure_cache_env() -> None:
    """Pin HF, Torch, and Ollama caches onto the persistent Modal Volume."""
    os.environ["HF_HOME"] = f"{CACHE_MOUNT_PATH}/hf_cache"
    os.environ["HF_HUB_CACHE"] = f"{CACHE_MOUNT_PATH}/hf_cache/hub"
    os.environ["HF_DATASETS_CACHE"] = f"{CACHE_MOUNT_PATH}/hf_cache/datasets"
    os.environ["TORCH_HOME"] = f"{CACHE_MOUNT_PATH}/torch"
    os.environ["OLLAMA_MODELS"] = f"{CACHE_MOUNT_PATH}/ollama"
    os.environ["VAANISETU_CACHE_DIR"] = CACHE_MOUNT_PATH
    os.environ["VAANISETU_PROFILE"] = "local_rtx_8gb"
    os.environ["VAANISETU_LICENSE_MODE"] = "commercial_clean"
    os.environ["VAANISETU_DEVICE"] = "cpu" if _USE_CPU_ONLY else "auto"
    os.environ.setdefault("ALLOWED_ORIGINS", ALLOWED_WEB_ORIGINS)
    for subdir in ("hf_cache/hub", "hf_cache/datasets", "torch", "ollama"):
        Path(CACHE_MOUNT_PATH, subdir).mkdir(parents=True, exist_ok=True)
    if APP_REMOTE_DIR not in sys.path:
        sys.path.insert(0, APP_REMOTE_DIR)


def _start_ollama_vlm_with_cache() -> subprocess.Popen[bytes] | None:
    """Launch local Ollama server inside the L4 container and ensure glm-ocr:q8_0 is cached."""
    ollama_env = os.environ.copy()
    ollama_env["OLLAMA_MODELS"] = f"{CACHE_MOUNT_PATH}/ollama"
    try:
        proc = subprocess.Popen(
            ["ollama", "serve"],
            env=ollama_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return None

    ready = False
    tags_body = ""
    for _ in range(20):
        try:
            with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.0) as resp:
                tags_body = resp.read().decode("utf-8", errors="replace")
                ready = True
                break
        except Exception:  # noqa: BLE001
            time.sleep(0.5)

    if not ready:
        proc.terminate()
        return None

    if "glm-ocr:q8_0" not in tags_body:
        subprocess.run(
            ["ollama", "pull", "glm-ocr:q8_0"],
            env=ollama_env,
            stdin=subprocess.DEVNULL,
            check=False,
            timeout=240,
        )
    os.environ["VAANISETU_GLM_OCR_URL"] = "http://127.0.0.1:11434/v1"
    os.environ["VAANISETU_GLM_OCR_MODEL"] = "glm-ocr:q8_0"
    return proc


@app.cls(
    image=vaanisetu_image,
    gpu=None if _USE_CPU_ONLY else "L4",
    cpu=4.0 if _USE_CPU_ONLY else None,
    memory=12288 if _USE_CPU_ONLY else 24576,
    scaledown_window=120,
    startup_timeout=600,
    timeout=600,
    volumes={CACHE_MOUNT_PATH: model_volume},
    secrets=[hf_secret],
)
class VaaniSetuL4Service:
    """24/7 scale-to-zero Modal FastAPI + WebSocket S2S + Document AI service."""

    _ollama_proc: subprocess.Popen[bytes] | None = None

    @modal.enter()
    def warm_runtime(self) -> None:
        """Load commercial-clean S2S + Mithi TTS (plus Ollama VLM on GPU) cleanly."""
        _configure_cache_env()

        from backend.api.ws_stream import create_app  # noqa: PLC0415
        from backend.core.hometown_resolver import HometownResolver  # noqa: PLC0415
        from backend.pipeline.local_rtx_profile import build_local_rtx_8gb_runtime  # noqa: PLC0415

        self.resolver = HometownResolver()
        self.runtime = build_local_rtx_8gb_runtime(
            cache_dir=Path(CACHE_MOUNT_PATH),
            license_mode="commercial_clean",
            device="cpu" if _USE_CPU_ONLY else "auto",
            resolver=self.resolver,
        )

        _ = self.runtime.vad_factory()
        if hasattr(self.runtime.asr, "warmup"):
            self.runtime.asr.warmup()
        if hasattr(self.runtime.mt, "warmup"):
            self.runtime.mt.warmup("hin_Deva", "tam_Taml")
            self.runtime.mt.warmup("eng_Latn", "hin_Deva")
        if hasattr(self.runtime.tts, "_ensure_loaded"):
            self.runtime.tts._ensure_loaded()

        if not _USE_CPU_ONLY:
            self._ollama_proc = _start_ollama_vlm_with_cache()
        model_volume.commit()
        self._fastapi_app = create_app(runtime=self.runtime, resolver=self.resolver)

    @modal.exit()
    def stop_sidecars(self) -> None:
        """Terminate background Ollama process cleanly when container scales down."""
        if self._ollama_proc is not None and self._ollama_proc.poll() is None:
            self._ollama_proc.terminate()
            try:
                self._ollama_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._ollama_proc.kill()

    @modal.asgi_app(label="vaanisetu-s2s")
    def web(self) -> Any:
        """Expose permanent HTTPS + WSS entrypoint (`https://<workspace>--vaanisetu-s2s.modal.run`)."""
        return self._fastapi_app
