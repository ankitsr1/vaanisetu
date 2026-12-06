"""Unified 100% Own-Model Registry & InferenceGateway for VaaniSetu.

All Speech, Document AI, Content Studio, and Voice Agent workflows route exclusively
through VaaniSetu's own self-hosted / local / L4 checkpoints (`0` external SaaS API proxies).
"""

from __future__ import annotations

import inspect
import logging
import os
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any

from backend.pipeline.interfaces import (
    synthesize_stream_resilient,
    validate_model_license,
)
from backend.pipeline.visual_retriever import EnterpriseVisualRetriever


def get_vram_telemetry() -> dict[str, Any]:
    """Read live CUDA VRAM allocation bounds safely (falls back cleanly on CPU hosts)."""
    budget_gb = float(os.environ.get("VAANISETU_VRAM_BUDGET_GB", "7.5"))
    try:
        import torch  # noqa: PLC0415

        if torch.cuda.is_available():
            free_b, total_b = torch.cuda.mem_get_info()
            used_b = max(0, total_b - free_b)
            used_gb = round(used_b / (1024**3), 3)
            free_gb = round(free_b / (1024**3), 3)
            total_gb = round(total_b / (1024**3), 3)
            return {
                "cuda_available": True,
                "device_name": torch.cuda.get_device_name(0),
                "used_gb": used_gb,
                "free_gb": free_gb,
                "total_gb": total_gb,
                "budget_gb": budget_gb,
                "pressure_pct": round((used_gb / max(0.1, total_gb)) * 100.0, 1),
                "within_budget": used_gb <= budget_gb or free_gb >= 0.4,
            }
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).debug("CUDA VRAM telemetry unavailable: %s", exc)
    return {
        "cuda_available": False,
        "device_name": os.environ.get("VAANISETU_DEVICE", "cpu"),
        "used_gb": 0.0,
        "free_gb": 0.0,
        "total_gb": 0.0,
        "budget_gb": budget_gb,
        "pressure_pct": 0.0,
        "within_budget": True,
    }


@dataclass(frozen=True)
class RegisteredModelSpec:
    """Metadata and commercial-license posture for a VaaniSetu model engine."""

    model_id: str
    stage: str  # vad | asr | mt | tts | document_vlm | agent_llm | retriever
    display_name: str
    repo_or_endpoint: str
    license_id: str
    device_target: str
    commercial_clean: bool
    vram_gb_est: float
    capabilities: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "capabilities": list(self.capabilities),
        }


@dataclass
class EngineTelemetry:
    """Rolling in-memory latency and call counters for an own-model stage."""

    calls: int = 0
    errors: int = 0
    last_latency_ms: float = 0.0
    _samples: deque[float] = field(default_factory=lambda: deque(maxlen=50))

    def record(self, latency_ms: float, *, ok: bool = True) -> None:
        self.calls += 1
        if not ok:
            self.errors += 1
        self.last_latency_ms = round(latency_ms, 2)
        self._samples.append(latency_ms)

    def to_dict(self) -> dict[str, Any]:
        avg_ms = (
            round(sum(self._samples) / len(self._samples), 2) if self._samples else 0.0
        )
        p95_ms = 0.0
        if self._samples:
            ordered = sorted(self._samples)
            idx = min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))
            p95_ms = round(ordered[idx], 2)
        return {
            "calls": self.calls,
            "errors": self.errors,
            "last_latency_ms": self.last_latency_ms,
            "avg_latency_ms": avg_ms,
            "p95_latency_ms": p95_ms,
        }


BUILTIN_OWN_MODELS: tuple[RegisteredModelSpec, ...] = (
    RegisteredModelSpec(
        model_id="vad_silero",
        stage="vad",
        display_name="Silero VAD Endpointing",
        repo_or_endpoint="snakers4/silero-vad",
        license_id="MIT",
        device_target="cpu",
        commercial_clean=True,
        vram_gb_est=0.05,
        capabilities=("barge_in", "32ms_frame_vad", "ambient_noise_shield"),
    ),
    RegisteredModelSpec(
        model_id="asr_indicconformer",
        stage="asr",
        display_name="IndicConformer INT8 ONNX",
        repo_or_endpoint="NiranjanYadavIN/indicconformer-sherpa-onnx",
        license_id="MIT",
        device_target="cpu",
        commercial_clean=True,
        vram_gb_est=0.2,
        capabilities=("22_indic_langs", "transcribe", "verbatim", "translit", "codemix"),
    ),
    RegisteredModelSpec(
        model_id="asr_indic_transcribe",
        stage="asr",
        display_name="Bodhan Indic-Transcribe Core",
        repo_or_endpoint="bodhan-ai/indic-transcribe-core",
        license_id="Indic Open Model License v1.0",
        device_target="cuda",
        commercial_clean=False,
        vram_gb_est=1.8,
        capabilities=("auto_lid", "22_indic_langs", "codemix"),
    ),
    RegisteredModelSpec(
        model_id="mt_indictrans2_ct2",
        stage="mt",
        display_name="IndicTrans2 CT2 INT8/FP16",
        repo_or_endpoint="ai4bharat/indictrans2-indic-indic-dist-320M",
        license_id="MIT",
        device_target="cuda",
        commercial_clean=True,
        vram_gb_est=0.65,
        capabilities=("22x22_direct", "en_indic", "indic_en", "clause_streaming"),
    ),
    RegisteredModelSpec(
        model_id="tts_mithi_v1",
        stage="tts",
        display_name="Mithi v1 Flash Neural TTS",
        repo_or_endpoint="Oomni/mithi-v1-flash",
        license_id="Apache-2.0",
        device_target="cuda",
        commercial_clean=True,
        vram_gb_est=0.55,
        capabilities=("24khz_pcm16", "clause_streaming", "pitch_pace_control"),
    ),
    RegisteredModelSpec(
        model_id="tts_indic_speak",
        stage="tts",
        display_name="Bodhan Indic-Speak SNAC",
        repo_or_endpoint="bodhan-ai/indic-speak",
        license_id="Indic Open Model License v1.0",
        device_target="cuda",
        commercial_clean=False,
        vram_gb_est=2.1,
        capabilities=("24khz_pcm16", "token_streaming", "expressive"),
    ),
    RegisteredModelSpec(
        model_id="doc_glm_ocr_local",
        stage="document_vlm",
        display_name="Local RTX GLM-OCR VLM (Ollama)",
        repo_or_endpoint="glm-ocr:q8_0@127.0.0.1:11434",
        license_id="MIT",
        device_target="cuda",
        commercial_clean=True,
        vram_gb_est=1.8,
        capabilities=("ocr", "tables", "bboxes", "extract", "classify", "split"),
    ),
    RegisteredModelSpec(
        model_id="doc_rapidocr_cpu",
        stage="document_vlm",
        display_name="RapidOCR + PyMuPDF Stage-0",
        repo_or_endpoint="local://rapidocr-onnxruntime",
        license_id="Apache-2.0",
        device_target="cpu",
        commercial_clean=True,
        vram_gb_est=0.1,
        capabilities=("digital_pdf", "office_ooxml", "scan_ocr"),
    ),
    RegisteredModelSpec(
        model_id="agent_llm_local_ollama",
        stage="agent_llm",
        display_name="VaaniSetu Own Dialogue Planner",
        repo_or_endpoint="local://vaanisetu-graph-planner+ollama",
        license_id="Apache-2.0",
        device_target="cpu+cuda",
        commercial_clean=True,
        vram_gb_est=0.0,
        capabilities=("graph_state_machine", "trai_guardrails", "tool_calling"),
    ),
    RegisteredModelSpec(
        model_id="vision_q_vision_edge",
        stage="vision_edge",
        display_name="Q-Vision AI Edge Detector + RapidOCR CUDA",
        repo_or_endpoint="local://q-vision-rapidocr+rf-detr-apache2",
        license_id="Apache-2.0",
        device_target="cuda+cpu",
        commercial_clean=True,
        vram_gb_est=0.25,
        capabilities=("object_anchors", "edge_ocr", "signage_translation", "6dof_smoothing"),
    ),
    RegisteredModelSpec(
        model_id="ar_nexus_fusion",
        stage="ar_nexus",
        display_name="Q-AR Nexus Multimodal HUD & Wearable Mesh",
        repo_or_endpoint="local://q-ar-nexus-fusion+indictrans2",
        license_id="MIT",
        device_target="cuda+cpu",
        commercial_clean=True,
        vram_gb_est=0.15,
        capabilities=("spatial_cues", "ar_cog_sync", "wearable_agent_mesh", "bridge_room_captions"),
    ),
)


class ModelRegistry:
    """Thread-safe catalog of VaaniSetu own-model stages with license verification."""

    def __init__(self, specs: tuple[RegisteredModelSpec, ...] = BUILTIN_OWN_MODELS) -> None:
        self._lock = threading.Lock()
        self._specs: dict[str, RegisteredModelSpec] = {}
        self._telemetry: dict[str, EngineTelemetry] = {}
        self.visual_retriever = EnterpriseVisualRetriever()
        for spec in specs:
            validate_model_license(spec.license_id, spec.repo_or_endpoint)
            self._specs[spec.model_id] = spec
            self._telemetry[spec.model_id] = EngineTelemetry()

    def list_models(self, *, commercial_only: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            items = []
            for spec in self._specs.values():
                if commercial_only and not spec.commercial_clean:
                    continue
                row = spec.to_dict()
                row["telemetry"] = self._telemetry[spec.model_id].to_dict()
                items.append(row)
            return items

    def record_call(self, model_id: str, latency_ms: float, *, ok: bool = True) -> None:
        with self._lock:
            stat = self._telemetry.get(model_id)
            if stat is not None:
                stat.record(latency_ms, ok=ok)

    def snapshot(self) -> dict[str, Any]:
        profile = os.environ.get("VAANISETU_PROFILE", "cloud_l4")
        license_mode = os.environ.get("VAANISETU_LICENSE_MODE", "open")
        commercial_only = license_mode.strip().lower() == "commercial_clean"
        models = self.list_models(commercial_only=commercial_only)
        return {
            "brand": "VaaniSetu Own-Model InferenceGateway",
            "third_party_ai_proxies": 0,
            "sovereign_own_models": True,
            "profile": profile,
            "license_mode": license_mode,
            "visual_index_enabled": self.visual_retriever.enabled,
            "vram": get_vram_telemetry(),
            "model_count": len(models),
            "models": models,
        }


class InferenceGateway:
    """Single internal facade wrapping VaaniSetu's own runtime + telemetry accounting."""

    def __init__(self, *, runtime_getter: Any, registry: ModelRegistry | None = None) -> None:
        self.runtime_getter = runtime_getter
        self.registry = registry or ModelRegistry()

    def translate_text(
        self,
        text: str,
        *,
        src_flores: str,
        tgt_flores: str,
        cache_bypass: bool = False,
    ) -> tuple[str, float]:
        t0 = time.perf_counter()
        rt = self.runtime_getter()
        ok = True
        try:
            sig = inspect.signature(rt.mt.translate)
            if "cache_bypass" in sig.parameters:
                out = rt.mt.translate(text, src_flores, tgt_flores, cache_bypass=cache_bypass)
            else:
                out = rt.mt.translate(text, src_flores, tgt_flores)
            return out, round((time.perf_counter() - t0) * 1000.0, 2)
        except Exception:
            ok = False
            raise
        finally:
            self.registry.record_call(
                "mt_indictrans2_ct2", round((time.perf_counter() - t0) * 1000.0, 2), ok=ok
            )

    def synthesize_pcm16(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cache_bypass: bool = False,
    ) -> tuple[bytes, int, float]:
        t0 = time.perf_counter()
        rt = self.runtime_getter()
        ok = True
        try:
            buf = bytearray()
            for chunk in synthesize_stream_resilient(
                rt.tts,
                text,
                tgt_lang=tgt_lang,
                speaker=speaker,
                cache_bypass=cache_bypass,
            ):
                buf.extend(chunk.pcm16_bytes)
            sr = int(getattr(rt.tts, "sample_rate", 24_000))
            return bytes(buf), sr, round((time.perf_counter() - t0) * 1000.0, 2)
        except Exception:
            ok = False
            raise
        finally:
            self.registry.record_call(
                "tts_mithi_v1", round((time.perf_counter() - t0) * 1000.0, 2), ok=ok
            )
