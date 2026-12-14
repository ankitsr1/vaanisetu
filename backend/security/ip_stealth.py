"""Zero-Model-Disclosure IP Stealth Firewall & Branded API Catalog for VaaniSetu."""

from __future__ import annotations

import hmac
import os
import re
from typing import Any

from fastapi import Request

_RX_MODELS = (
    r"(?:qwen(?:3(?:\.5)?|2\.5)(?:[-_]?vl)?|gemma\d*|deepseek-r1[\w.-]*"
    r"|(?:hf\.co/[\w.-]+/)?olmocr(?:[-_][\w.-]+)?|xtragpt|lightonocr(?:[-_][\w.-]+)?"
    r"|[a-z]:[\\/]ai[\\/]models(?:[\\/][\w.\\/-]*)?)(?::[\w.-]+)?"
)
FORBIDDEN_PUBLIC_LEAK_RE = re.compile(
    _RX_MODELS + r"|"
    r"rtx\s*4060|\brtx\b|rtx_cuda|local_rtx_8gb|glm[-_]?ocr|q8_0|rapidocr|indicconformer|"
    r"indictrans2|silero|gtcrn|ctranslate2|\bct2\b|rf[-_]?detr|d[-_]?fine|smolvlm|"
    r"pymupdf|cudaexecutionprovider|vram_gb|\bmithi\b|sherpa|kokoro|piper|ollama|huggingface\.co|"
    r"ocr[-_]?decision|\bflide\b|paddleocr|bodhan|127\.0\.0\.1:8000|"
    r"https?://[^\s\"'<>]*trycloudflare\.com",
    re.IGNORECASE,
)

PUBLIC_MODEL_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "model_id": "vaani-vad-v2",
        "stage": "vad",
        "display_name": "Vaani-VAD™ Sub-20ms Streaming Endpoint & Barge-In",
        "license_id": "MIT",
        "commercial_clean": True,
        "tier": "proprietary_sovereign",
        "capabilities": ["streaming_endpointing", "instant_barge_in", "noise_shield"],
    },
    {
        "model_id": "vaani-pulse-v2",
        "stage": "asr",
        "display_name": "Vaani-Pulse™ v2 Multilingual Auto-LID & Short-Reply ASR",
        "license_id": "MIT",
        "commercial_clean": True,
        "tier": "proprietary_sovereign",
        "capabilities": ["22_scheduled_langs", "dual_auto_lid", "short_reply_under_250ms"],
    },
    {
        "model_id": "vaani-bridge-v2",
        "stage": "mt",
        "display_name": "Vaani-Bridge™ v2 Direct 22×22 Neural Translation",
        "license_id": "MIT",
        "commercial_clean": True,
        "tier": "proprietary_sovereign",
        "capabilities": ["22x22_direct_mt", "hometown_lexicon_shield", "dpdp_zero_disk"],
    },
    {
        "model_id": "vaani-voice-hd",
        "stage": "tts",
        "display_name": "Vaani-Voice™ HD 24 kHz Clause-Streaming Neural Synthesis",
        "license_id": "Apache-2.0",
        "commercial_clean": True,
        "tier": "proprietary_sovereign",
        "capabilities": ["24khz_pcm16", "clause_streaming", "pitch_pace_control"],
    },
    {
        "model_id": "vaani-vision-v2",
        "stage": "document_vlm",
        "display_name": "Vaani-Vision™ Pro Multi-Pass OCR & Grounding Engine",
        "license_id": "MIT / Apache-2.0",
        "commercial_clean": True,
        "tier": "proprietary_sovereign",
        "capabilities": ["ocr", "low_dpi_restoration", "bbox_grounding", "indian_checksums"],
    },
    {
        "model_id": "vaani-agent-v2",
        "stage": "agent_llm",
        "display_name": "Vaani-Agent™ Deterministic State-Machine Orchestrator",
        "license_id": "Apache-2.0",
        "commercial_clean": True,
        "tier": "proprietary_sovereign",
        "capabilities": ["graph_state_machine", "trai_dnd_guardrails", "auto_monitoring"],
    },
    {
        "model_id": "q-ar-nexus-v2",
        "stage": "ar_nexus",
        "display_name": "Q-AR Nexus™ Multimodal Spatial HUD & Wearable Mesh",
        "license_id": "MIT",
        "commercial_clean": True,
        "tier": "proprietary_sovereign",
        "capabilities": ["spatial_cues", "ar_cog_sync", "wearable_agent_mesh", "bridge_rooms"],
    },
)

_TEXT_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(_RX_MODELS, re.IGNORECASE), "Vaani-Rx™ Vision"),
    (
        re.compile(r"https?://huggingface\.co/[^\s\"'<>]+", re.IGNORECASE),
        "https://vaanisetu.pages.dev/products/edge",
    ),
    (re.compile(r"rtx_cuda_rapidocr\+glm_ocr", re.IGNORECASE), "Vaani-Vision™ Pro"),
    (re.compile(r"vlm_routing_glm_ocr_paddle_vl", re.IGNORECASE), "vaani_vision_multi_pass"),
    (re.compile(r"cuda_warm_rapidocr", re.IGNORECASE), "vaani_vision_accelerated"),
    (re.compile(r"stage0_pymupdf|pymupdf_native|pymupdf", re.IGNORECASE), "Vaani-Doc™ Stage-0"),
    (re.compile(r"glm[-_]?ocr(?::q8_0|_http|_mock)?", re.IGNORECASE), "Vaani-Vision™ Pro"),
    (re.compile(r"rapidocr(?:_onnxruntime|_onnx|_roi|_test)?", re.IGNORECASE), "Vaani-Vision™ Pro"),
    (
        re.compile(
            r"oomni\s+mithi\s+v1\s+flash|mithi\s+v1\s+flash|mithi\s+ttfa|\bmithi\b", re.IGNORECASE
        ),
        "Vaani-Voice™ HD",
    ),
    (
        re.compile(r"indicconformer(?:\s+sherpa)?|sherpa[-_]?onnx|sherpa", re.IGNORECASE),
        "Vaani-Pulse™",
    ),
    (
        re.compile(
            r"indictrans2(?:\s+1b)?|ctranslate2(?:\s+int8)?|\bct2\b(?:\s+int8)?", re.IGNORECASE
        ),
        "Vaani-Bridge™",
    ),
    (re.compile(r"silero\s*vad|silero", re.IGNORECASE), "Vaani-VAD™"),
    (re.compile(r"\bgtcrn\b", re.IGNORECASE), "Vaani-Clean™"),
    (
        re.compile(r"rf[-_]?detr(?:[-_]?n)?|d[-_]?fine(?:[-_]?n)?|smolvlm", re.IGNORECASE),
        "Vaani-Vision™ Edge",
    ),
    (re.compile(r"\bkokoro\b|\bpiper\b", re.IGNORECASE), "Vaani-Voice™ Edge"),
    (
        re.compile(
            r"(?:laptop\s+)?rtx\s*4060(?:\s+gpu)?|local_rtx_8gb|rtx_cuda|\brtx\b",
            re.IGNORECASE,
        ),
        "VaaniSetu Sovereign GPU",
    ),
    (
        re.compile(r"cudaexecutionprovider|vram_gb_est|ollama|q8_0", re.IGNORECASE),
        "VaaniSetu Compute",
    ),
    (re.compile(r"ocr[-_]?decision(?:[-_]?0\.8b)?|\bflide\b", re.IGNORECASE), "Vaani-Verify™"),
    (re.compile(r"paddleocr", re.IGNORECASE), "Vaani-Vision™ Pro"),
    (re.compile(r"\bbodhan\b", re.IGNORECASE), "VaaniSetu Research"),
    (
        re.compile(
            r"https?://(?:127\.0\.0\.1:8000|[a-z0-9.-]*trycloudflare\.com)[^\s\"'<>]*",
            re.IGNORECASE,
        ),
        "https://vaanisetu-api.hukum-ki-tikki.workers.dev",
    ),
    (re.compile(r"127\.0\.0\.1:8000", re.IGNORECASE), "vaanisetu-api.hukum-ki-tikki.workers.dev"),
)

_SENSITIVE_PUBLIC_KEYS: frozenset[str] = frozenset(
    {
        "vram",
        "vram_gb_est",
        "repo_or_endpoint",
        "ollama_warm",
        "ollama",
        "daemon",
        "execution_provider",
        "weights_configured",
        "hardware_profiles",
        "profile",
        "device_target",
    }
)

_PROXY_HEADER_NAMES: tuple[str, ...] = (
    "cf-connecting-ip",
    "cf-ray",
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "x-forwarded-port",
    "x-real-ip",
    "true-client-ip",
    "x-cluster-client-ip",
    "forwarded",
    "via",
    "cdn-loop",
    "x-vaanisetu-public",
)
_ABS_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\(?:[^\s\"'<>|]+\\)*[^\s\"'<>|]*")
_ABS_POSIX_PATH_RE = re.compile(
    r"(?:^|(?<=[\s(\"'=,:]))/(?:home|Users|var|opt|srv|root|etc|app|workspace|content)/[^\s\"'<>)]+"
)

_LOCAL_HOSTS: frozenset[str] = frozenset(
    {"127.0.0.1", "localhost", "::1", "[::1]", "testserver", ""}
)
_LOCAL_CLIENTS: frozenset[str] = frozenset({"127.0.0.1", "::1", "testclient"})


def map_public_engine_label(raw_engine: str) -> str:
    """Map internal OCR/VLM engine identifiers to branded VaaniSetu product names."""
    val = (raw_engine or "").strip()
    low = val.lower()
    if re.search(_RX_MODELS, low):
        return "Vaani-Rx™ Vision"
    if any(
        tok in low
        for tok in ("pymupdf", "pypdf", "python_docx", "openpyxl", "python_pptx", "stage0")
    ):
        return "Vaani-Doc™ Stage-0"
    if not val or any(
        tok in low for tok in ("glm", "rapidocr", "vlm", "rtx", "cuda", "pillow", "pdf_ocr")
    ):
        return "Vaani-Vision™ Pro"
    if FORBIDDEN_PUBLIC_LEAK_RE.search(val):
        return "Vaani-Vision™ Pro"
    return val


def sanitize_public_text(text: str) -> str:
    """Scrub internal model names, runtimes, quantization tags, and filesystem paths."""
    cleaned = str(text or "")
    cleaned = _ABS_WIN_PATH_RE.sub("[path]", cleaned)
    cleaned = _ABS_POSIX_PATH_RE.sub("[path]", cleaned)
    for pat, repl in _TEXT_REPLACEMENTS:
        cleaned = pat.sub(repl, cleaned)
    if FORBIDDEN_PUBLIC_LEAK_RE.search(cleaned):
        cleaned = FORBIDDEN_PUBLIC_LEAK_RE.sub("VaaniSetu Compute", cleaned)
    return cleaned


def sanitize_public_error(
    exc: BaseException | str,
    fallback: str = "Request processing failed.",
) -> str:
    """Return a public-safe, path-scrubbed single-line error message."""
    raw = str(exc or "").strip()
    if not raw or "Traceback" in raw or 'File "' in raw:
        return fallback
    cleaned = sanitize_public_text(raw).splitlines()[0].strip()
    return cleaned[:200] if cleaned else fallback


def sanitize_public_payload(obj: Any) -> Any:
    """Recursively strip/brand internal model disclosures from public JSON/SSE payloads."""
    if isinstance(obj, str):
        return sanitize_public_text(obj)
    if isinstance(obj, list):
        return [sanitize_public_payload(item) for item in obj]
    if isinstance(obj, tuple):
        return [sanitize_public_payload(item) for item in obj]
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k in _SENSITIVE_PUBLIC_KEYS:
                continue
            safe_key = (
                sanitize_public_text(k)
                if isinstance(k, str) and FORBIDDEN_PUBLIC_LEAK_RE.search(k)
                else k
            )
            if k in {"ocr_engine", "gpu_engine_used", "engine_used"} and isinstance(v, str):
                out[safe_key] = map_public_engine_label(v)
            elif k == "detector" and isinstance(v, dict):
                out[safe_key] = {
                    "engine_id": "vaani_vision_edge",
                    "display_name": "Vaani-Vision™ Edge Detector",
                    "license_id": str(v.get("license_id") or "Apache-2.0"),
                    "commercial_clean": True,
                }
            else:
                out[safe_key] = sanitize_public_payload(v)
        return out
    return obj


def is_internal_diag_authorized(
    request: Request,
    *,
    require_explicit_opt_in: bool = False,
) -> bool:
    """Return True ONLY for verified admin key or direct unproxied local loopback probes."""
    admin_secret = os.environ.get("VAANISETU_ADMIN_KEY", "").strip()
    supplied_key = str(request.headers.get("x-admin-key") or "").strip()
    if admin_secret and supplied_key and hmac.compare_digest(supplied_key, admin_secret):
        return True

    pub_flag = str(request.query_params.get("public", "")).strip().lower()
    if pub_flag in {"1", "true", "yes"}:
        return False

    for hdr in _PROXY_HEADER_NAMES:
        if request.headers.get(hdr):
            return False

    host_raw = str(request.headers.get("host") or "").strip().lower()
    if host_raw.startswith("["):
        host_name = host_raw.split("]")[0] + "]"
    else:
        host_name = host_raw.split(":")[0]
    if host_name not in _LOCAL_HOSTS:
        return False

    client_host = str(request.client.host if request.client else "").strip().lower()
    if client_host not in _LOCAL_CLIENTS:
        return False

    if require_explicit_opt_in:
        return str(request.query_params.get("internal_diag", "")).strip() == "1"
    return True


def build_public_model_registry_payload() -> dict[str, Any]:
    """Return branded public VaaniSetu API catalog with zero open-source leaks."""
    return {
        "brand": "VaaniSetu Proprietary Sovereign AI Suite",
        "third_party_ai_proxies": 0,
        "sovereign_own_models": True,
        "visual_index_enabled": True,
        "model_count": len(PUBLIC_MODEL_CATALOG),
        "models": [dict(spec) for spec in PUBLIC_MODEL_CATALOG],
    }


def build_public_health_payload(
    *,
    platform_version: str,
    warm_ready: bool,
    keepalive_pings: int,
    uptime_sec: float,
    persistence: dict[str, Any],
    languages: int,
) -> dict[str, Any]:
    """Return O(1) public /health payload with zero runtime/model/GPU disclosures."""
    return {
        "status": "ok",
        "brand": "VaaniSetu Sovereign Stack",
        "platform_version": platform_version,
        "warm_ready": warm_ready,
        "keepalive_pings": keepalive_pings,
        "uptime_sec": uptime_sec,
        "languages": languages,
        "persistence": {
            "engine": str(persistence.get("engine", "sqlite3")),
            "wal_enabled": bool(persistence.get("wal_enabled", False)),
            "audio_bytes_persisted": int(persistence.get("audio_bytes_persisted", 0)),
        },
        "third_party_ai_proxies": 0,
    }


def sanitize_health_body_for_request(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """Return stealth /health payload publicly while keeping loopback daemon telemetry intact."""
    daemon = body.get("daemon") if isinstance(body.get("daemon"), dict) else {}
    warm_ready = bool(body.get("ollama_warm", False))
    if not is_internal_diag_authorized(request, require_explicit_opt_in=False):
        return build_public_health_payload(
            platform_version="2.8.0",
            warm_ready=warm_ready,
            keepalive_pings=int(daemon.get("keepalive_pings", 0)),
            uptime_sec=float(daemon.get("uptime_sec", 0.0)),
            persistence=body.get("persistence")
            if isinstance(body.get("persistence"), dict)
            else {},
            languages=int(body.get("languages", 23)),
        )
    out = dict(body)
    out["warm_ready"] = warm_ready
    if (
        isinstance(daemon, dict)
        and str(request.query_params.get("internal_diag", "")).strip() != "1"
    ):
        out["daemon"] = {k: v for k, v in daemon.items() if k != "model"}
    return out


def format_registry_for_request(
    request: Request,
    internal_snapshot: dict[str, Any],
    *,
    require_explicit_opt_in: bool = False,
) -> dict[str, Any]:
    """Gate internal VRAM/CUDA/model diagnostics behind admin or direct unproxied loopback."""
    if is_internal_diag_authorized(request, require_explicit_opt_in=require_explicit_opt_in):
        return internal_snapshot
    reg = build_public_model_registry_payload()
    reg["visual_index_enabled"] = bool(internal_snapshot.get("visual_index_enabled", True))
    return reg


def format_telemetry_for_request(
    request: Request,
    internal_snapshot: dict[str, Any],
    persistence: dict[str, Any],
) -> dict[str, Any]:
    """Return full telemetry for local loopback verifier, strict stealth summary publicly."""
    if is_internal_diag_authorized(request, require_explicit_opt_in=False):
        return {
            "brand": internal_snapshot["brand"],
            "sovereign_own_models": True,
            "third_party_ai_proxies": 0,
            "profile": internal_snapshot["profile"],
            "license_mode": internal_snapshot["license_mode"],
            "vram": internal_snapshot["vram"],
            "persistence": persistence,
            "stages": {
                m["model_id"]: {
                    "stage": m["stage"],
                    "display_name": m["display_name"],
                    "license_id": m["license_id"],
                    **m["telemetry"],
                }
                for m in internal_snapshot["models"]
            },
        }
    return {
        "brand": "VaaniSetu Proprietary Sovereign AI Suite",
        "sovereign_own_models": True,
        "third_party_ai_proxies": 0,
        "persistence": {
            "engine": str(persistence.get("engine", "sqlite3")),
            "wal_enabled": bool(persistence.get("wal_enabled", False)),
            "audio_bytes_persisted": int(persistence.get("audio_bytes_persisted", 0)),
        },
        "stages": {
            spec["model_id"]: {
                "stage": spec["stage"],
                "display_name": spec["display_name"],
                "license_id": spec["license_id"],
                "status": "ready",
            }
            for spec in PUBLIC_MODEL_CATALOG
        },
    }
