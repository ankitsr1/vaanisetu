"""FastAPI router for Edge pack catalog (GET /v1/edge/packs) and routing (POST /v1/edge/route)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.core.hometown_resolver import HometownResolver
from backend.edge.hardware_router import DeviceTelemetry, HardwareRouter
from backend.security.guard import SecurityPolicy, SlidingWindowRateLimiter, assert_https_url
from backend.security.ip_stealth import sanitize_public_error
from backend.storage.r2_store import resolve_pack_store
from edge_export.build_pack_manifest import build_default_manifest, validate_manifest_document

DEFAULT_MANIFEST_CANDIDATES: tuple[Path, ...] = (
    Path(__file__).resolve().parents[2] / "benchmarks" / "phase3_pack_manifest.json",
)


class EdgeRouteRequest(BaseModel):
    """Validated device telemetry payload from Flutter/Web clients."""

    model_config = ConfigDict(extra="forbid")

    total_ram_gb: float = Field(..., gt=0.0, le=2048.0)
    free_ram_gb: float = Field(..., ge=0.0, le=2048.0)
    free_storage_gb: float = Field(..., ge=0.0, le=65536.0)
    cpu_arch: str = Field(default="arm64-v8a", max_length=32)
    has_webgpu: bool = False
    network_rtt_ms: float | None = Field(default=80.0, ge=0.0, le=120000.0)
    is_offline: bool = False
    ws_disconnected: bool = False
    downloaded_packs: list[str] = Field(default_factory=list, max_length=64)
    target_lang: str | None = Field(default=None, max_length=24)
    hometown: str | None = Field(default=None, max_length=80)
    battery_percent: float = Field(default=100.0, ge=0.0, le=100.0)
    thermal_throttled: bool = False
    prefer_edge: bool = True
    offline_privacy_only: bool = False


class PackCatalog:
    """Loads, validates, and filters downloadable offline pack manifests."""

    def __init__(self, manifest_path: Path | None = None) -> None:
        self._manifest_path = manifest_path
        self._manifest: dict[str, Any] | None = None

    def get_manifest(self) -> dict[str, Any]:
        """Load cached manifest or build a validated default catalog."""
        if self._manifest is not None:
            return self._manifest
        candidate = self._manifest_path
        if candidate is None:
            candidate = next((p for p in DEFAULT_MANIFEST_CANDIDATES if p.is_file()), None)
        if candidate is not None and candidate.is_file():
            loaded = json.loads(candidate.read_text(encoding="utf-8"))
            validate_manifest_document(loaded)
            self._manifest = self._apply_store_urls(loaded)
        else:
            self._manifest = self._apply_store_urls(build_default_manifest())
        return self._manifest

    @staticmethod
    def _apply_store_urls(manifest: dict[str, Any]) -> dict[str, Any]:
        store = resolve_pack_store()
        mt_slugs = {
            "mt-ct2-indic-indic-320m-int8": "mt_ct2_int8/indictrans2-indic-indic-dist-320M.tar",
            "mt-ct2-en-indic-200m-int8": "mt_ct2_int8/indictrans2-en-indic-dist-200M.tar",
            "mt-ct2-indic-en-200m-int8": "mt_ct2_int8/indictrans2-indic-en-dist-200M.tar",
        }
        updated_packs: list[dict[str, Any]] = []
        for entry in manifest.get("packs", []):
            item = dict(entry)
            pid = str(item.get("pack_id", ""))
            if pid in mt_slugs:
                item["download_url"] = store.get_download_url(mt_slugs[pid])
            item["download_url"] = assert_https_url(str(item.get("download_url", "")))
            updated_packs.append(item)
        return {**manifest, "packs": updated_packs}

    def list_packs(
        self,
        *,
        tier: str | None = None,
        lang: str | None = None,
        role: str | None = None,
    ) -> list[dict[str, Any]]:
        """Filter manifest packs by tier, target language, or model role."""
        manifest = self.get_manifest()
        packs = list(manifest.get("packs", []))
        if tier:
            t_norm = tier.strip().upper()
            packs = [p for p in packs if str(p.get("tier", "")).upper() == t_norm]
        if role:
            r_norm = role.strip().lower()
            packs = [p for p in packs if str(p.get("role", "")).lower() == r_norm]
        if lang:
            l_norm = lang.strip().lower()
            packs = [p for p in packs if l_norm in {x.lower() for x in p.get("languages", [])}]
        return packs


def create_edge_router(
    *,
    catalog: PackCatalog | None = None,
    hardware_router: HardwareRouter | None = None,
    resolver: HometownResolver | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> APIRouter:
    """Construct FastAPI router exposing /v1/edge/packs and /v1/edge/route."""
    router = APIRouter(prefix="/v1/edge", tags=["edge"])
    shared_catalog = catalog or PackCatalog()
    shared_hw = hardware_router or HardwareRouter()
    shared_resolver = resolver or HometownResolver()
    shared_rl = rate_limiter or SlidingWindowRateLimiter(max_requests=120, window_seconds=60.0)

    @router.get("/packs")
    async def get_edge_packs(
        tier: Annotated[str | None, Query()] = None,
        lang: Annotated[str | None, Query()] = None,
        role: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        manifest = shared_catalog.get_manifest()
        filtered = shared_catalog.list_packs(tier=tier, lang=lang, role=role)
        return {
            "schema_version": manifest["schema_version"],
            "generated_at": manifest["generated_at"],
            "count": len(filtered),
            "packs": filtered,
        }

    @router.post("/route")
    async def post_edge_route(req: EdgeRouteRequest, request: Request) -> dict[str, Any]:
        client_ip = SecurityPolicy.extract_client_ip(request)
        if not shared_rl.allow(client_ip):
            raise HTTPException(status_code=429, detail="Routing rate limit exceeded")
        resolved_lang = "hi"
        hometown_meta: dict[str, Any] | None = None
        query = (req.hometown or "").strip() or (req.target_lang or "").strip()
        if query:
            try:
                match = shared_resolver.resolve(query)
                resolved_lang = match.language.code
                hometown_meta = match.to_dict()
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

        telemetry = DeviceTelemetry(
            total_ram_gb=req.total_ram_gb,
            free_ram_gb=req.free_ram_gb,
            free_storage_gb=req.free_storage_gb,
            cpu_arch=req.cpu_arch,
            has_webgpu=req.has_webgpu,
            network_rtt_ms=req.network_rtt_ms,
            is_offline=req.is_offline,
            ws_disconnected=req.ws_disconnected,
            downloaded_packs=tuple(req.downloaded_packs),
            target_lang=resolved_lang,
            battery_percent=req.battery_percent,
            thermal_throttled=req.thermal_throttled,
            prefer_edge=req.prefer_edge,
            offline_privacy_only=req.offline_privacy_only,
        )
        decision = shared_hw.select_tier(telemetry)
        return {
            "target_lang": resolved_lang,
            "resolved_target": hometown_meta,
            **decision.to_dict(),
        }

    return router
