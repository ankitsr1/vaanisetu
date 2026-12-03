"""3-tier hardware-aware execution router shared by backend and Flutter clients."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

FLAGSHIP_PACK_ID = "tier1-flagship-all22"
TIER1_MIN_TOTAL_RAM_GB = 8.0
TIER1_MIN_FREE_RAM_GB = 3.5
TIER2_MIN_TOTAL_RAM_GB = 4.0
TIER2_MIN_FREE_RAM_GB = 1.8
NETWORK_FAILOVER_RTT_MS = 450.0

# Mithi-v1-flash supports 11 languages; Tier 2 offline synthesis uses Mithi.
MIDRANGE_LANGUAGES: frozenset[str] = frozenset(
    {"hi", "en", "bn", "gu", "kn", "ml", "mr", "or", "pa", "ta", "te"}
)


class ExecutionTier(StrEnum):
    """Execution placement selected by HardwareRouter."""

    FLAGSHIP_EDGE = "FLAGSHIP_EDGE"
    MIDRANGE_EDGE = "MIDRANGE_EDGE"
    CLOUD_STREAMING = "CLOUD_STREAMING"


@dataclass(frozen=True)
class DeviceTelemetry:
    """Device hardware, memory, thermal, cache, and network state from Flutter/Web."""

    total_ram_gb: float
    free_ram_gb: float
    free_storage_gb: float
    cpu_arch: str = "arm64-v8a"
    has_webgpu: bool = False
    network_rtt_ms: float | None = 80.0
    is_offline: bool = False
    ws_disconnected: bool = False
    downloaded_packs: tuple[str, ...] = ()
    target_lang: str = "hi"
    battery_percent: float = 100.0
    thermal_throttled: bool = False
    prefer_edge: bool = True
    offline_privacy_only: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialize telemetry for logging or JSON diagnostics."""
        return {
            "total_ram_gb": self.total_ram_gb,
            "free_ram_gb": self.free_ram_gb,
            "free_storage_gb": self.free_storage_gb,
            "cpu_arch": self.cpu_arch,
            "has_webgpu": self.has_webgpu,
            "network_rtt_ms": self.network_rtt_ms,
            "is_offline": self.is_offline,
            "ws_disconnected": self.ws_disconnected,
            "downloaded_packs": list(self.downloaded_packs),
            "target_lang": self.target_lang,
            "battery_percent": self.battery_percent,
            "thermal_throttled": self.thermal_throttled,
            "prefer_edge": self.prefer_edge,
            "offline_privacy_only": self.offline_privacy_only,
        }


@dataclass(frozen=True)
class RoutingDecision:
    """Deterministic tier & backend stack returned to client or WS orchestrator."""

    tier: ExecutionTier
    reason: str
    asr_backend: str
    mt_backend: str
    tts_backend: str
    vad_backend: str
    failover_active: bool = False
    edge_ready: bool = False
    recommended_pack_ids: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """Serialize routing outcome for POST /v1/edge/route."""
        return {
            "tier": self.tier.value,
            "reason": self.reason,
            "asr_backend": self.asr_backend,
            "mt_backend": self.mt_backend,
            "tts_backend": self.tts_backend,
            "vad_backend": self.vad_backend,
            "failover_active": self.failover_active,
            "edge_ready": self.edge_ready,
            "recommended_pack_ids": list(self.recommended_pack_ids),
        }


def midrange_pack_id(lang_code: str) -> str:
    """Canonical pack identifier for a Tier 2 language bundle."""
    return f"tier2-midrange-{lang_code.strip().lower()}"


class HardwareRouter:
    """Selects Tier 1 Flagship Edge, Tier 2 Mid-Range Edge, or Tier 3 Cloud Streaming."""

    def _has_flagship_pack(self, packs: set[str]) -> bool:
        return FLAGSHIP_PACK_ID in packs

    def _has_midrange_pack(self, packs: set[str], target_lang: str) -> bool:
        lang = target_lang.strip().lower()
        if lang not in MIDRANGE_LANGUAGES:
            return False
        return midrange_pack_id(lang) in packs or "tier2-midrange-core" in packs

    def _recommend_packs(self, telemetry: DeviceTelemetry) -> tuple[str, ...]:
        lang = telemetry.target_lang.strip().lower()
        recs: list[str] = []
        if (
            telemetry.total_ram_gb >= TIER1_MIN_TOTAL_RAM_GB
            and telemetry.free_storage_gb >= 4.0
        ):
            recs.append(FLAGSHIP_PACK_ID)
        if (
            telemetry.total_ram_gb >= TIER2_MIN_TOTAL_RAM_GB
            and lang in MIDRANGE_LANGUAGES
            and telemetry.free_storage_gb >= 0.85
        ):
            recs.append(midrange_pack_id(lang))
        return tuple(recs)

    def _build_flagship_decision(
        self, reason: str, *, failover: bool
    ) -> RoutingDecision:
        return RoutingDecision(
            tier=ExecutionTier.FLAGSHIP_EDGE,
            reason=reason,
            asr_backend="adidsh/indic-transcribe-core-int8-onnx",
            mt_backend="ct2-int8:ai4bharat/indictrans2-indic-indic-dist-320M+dist-200M",
            tts_backend="adidsh/indic-speak-int8-onnx",
            vad_backend="snakers4/silero-vad-onnx",
            failover_active=failover,
            edge_ready=True,
            recommended_pack_ids=(FLAGSHIP_PACK_ID,),
        )

    def _build_midrange_decision(
        self, lang: str, reason: str, *, failover: bool
    ) -> RoutingDecision:
        pack_id = midrange_pack_id(lang)
        return RoutingDecision(
            tier=ExecutionTier.MIDRANGE_EDGE,
            reason=reason,
            asr_backend=f"NiranjanYadavIN/indicconformer-sherpa-onnx/{lang}",
            mt_backend="ct2-int8:ai4bharat/indictrans2-indic-indic-dist-320M+dist-200M",
            tts_backend="Oomni/mithi-v1-flash",
            vad_backend="snakers4/silero-vad-onnx",
            failover_active=failover,
            edge_ready=True,
            recommended_pack_ids=(pack_id,),
        )

    def _build_cloud_decision(
        self,
        telemetry: DeviceTelemetry,
        reason: str,
        *,
        failover: bool = False,
    ) -> RoutingDecision:
        return RoutingDecision(
            tier=ExecutionTier.CLOUD_STREAMING,
            reason=reason,
            asr_backend="cloud:bodhan-ai/indic-transcribe-core",
            mt_backend="cloud:ai4bharat/indictrans2-isolated-rpc",
            tts_backend="cloud:bodhan-ai/indic-speak-stream",
            vad_backend="snakers4/silero-vad-onnx",
            failover_active=failover,
            edge_ready=False,
            recommended_pack_ids=self._recommend_packs(telemetry),
        )

    def select_tier(self, telemetry: DeviceTelemetry) -> RoutingDecision:
        """Deterministically choose execution tier from live hardware & network signals."""
        lang = telemetry.target_lang.strip().lower()
        packs = {p.strip() for p in telemetry.downloaded_packs if p.strip()}
        has_t1 = self._has_flagship_pack(packs)
        has_t2 = self._has_midrange_pack(packs, lang)
        high_rtt = (
            telemetry.network_rtt_ms is not None
            and telemetry.network_rtt_ms > NETWORK_FAILOVER_RTT_MS
        )
        network_degraded = telemetry.is_offline or telemetry.ws_disconnected or high_rtt
        tier1_mem_ok = (
            telemetry.total_ram_gb >= TIER1_MIN_TOTAL_RAM_GB
            and telemetry.free_ram_gb >= TIER1_MIN_FREE_RAM_GB
        )
        tier2_mem_ok = (
            telemetry.total_ram_gb >= TIER2_MIN_TOTAL_RAM_GB
            and telemetry.free_ram_gb >= TIER2_MIN_FREE_RAM_GB
        )

        privacy_locked = telemetry.offline_privacy_only
        # Protect device from OOM or thermal shutdown when online cloud path is allowed & healthy.
        if telemetry.thermal_throttled and not network_degraded and not privacy_locked:
            return self._build_cloud_decision(
                telemetry, "Thermal throttling active; offloading inference to Cloud WS"
            )
        if telemetry.battery_percent < 12.0 and not network_degraded and not privacy_locked:
            return self._build_cloud_decision(
                telemetry, "Battery critically low (<12%); offloading inference to Cloud WS"
            )
        if (
            telemetry.total_ram_gb < TIER2_MIN_TOTAL_RAM_GB
            or telemetry.free_ram_gb < TIER2_MIN_FREE_RAM_GB
        ):
            if not network_degraded and not privacy_locked:
                return self._build_cloud_decision(
                    telemetry,
                    f"Insufficient RAM ({telemetry.free_ram_gb:.1f}/"
                    f"{telemetry.total_ram_gb:.1f} GB) for edge packs; using Cloud WS",
                )

        # Failover path, privacy-only mode, or user preference for installed edge packs.
        allow_edge = network_degraded or telemetry.prefer_edge or privacy_locked
        if allow_edge and has_t1 and tier1_mem_ok:
            reason = (
                "Offline privacy mode locked to local Flagship Edge"
                if privacy_locked
                else (
                    "Automatic failover to Flagship Edge due to degraded/offline network"
                    if network_degraded
                    else "Flagship Edge pack ready with sufficient RAM "
                    "(>= 8 GB total, >= 3.5 GB free)"
                )
            )
            return self._build_flagship_decision(
                reason, failover=(network_degraded and not privacy_locked)
            )

        if (
            (network_degraded or telemetry.prefer_edge or privacy_locked)
            and has_t2
            and tier2_mem_ok
            and lang in MIDRANGE_LANGUAGES
        ):
            reason = (
                f"Offline privacy mode locked to local Mid-Range Edge for {lang!r}"
                if privacy_locked
                else (
                    "Automatic failover to Mid-Range Edge due to degraded/offline network"
                    if network_degraded
                    else f"Mid-Range Edge pack ready for {lang!r}"
                )
            )
            return self._build_midrange_decision(
                lang, reason, failover=(network_degraded and not privacy_locked)
            )

        if telemetry.is_offline or privacy_locked:
            prefix = (
                "Offline privacy mode blocks Cloud WS"
                if privacy_locked
                else "Device offline"
            )
            return RoutingDecision(
                tier=ExecutionTier.CLOUD_STREAMING,
                reason=(
                    f"{prefix} and no compatible cached edge pack for {lang!r} "
                    f"(free RAM {telemetry.free_ram_gb:.1f} GB)"
                ),
                asr_backend="unavailable_offline",
                mt_backend="unavailable_offline",
                tts_backend="unavailable_offline",
                vad_backend="snakers4/silero-vad-onnx",
                failover_active=False,
                edge_ready=False,
                recommended_pack_ids=self._recommend_packs(telemetry),
            )

        if lang not in MIDRANGE_LANGUAGES and not tier1_mem_ok:
            return self._build_cloud_decision(
                telemetry,
                f"Low-resource language {lang!r} requires Flagship (>= 8 GB RAM) pack or Cloud WS",
            )

        return self._build_cloud_decision(
            telemetry,
            "No offline edge pack cached locally; routing via local Silero VAD -> Cloud WS",
        )
