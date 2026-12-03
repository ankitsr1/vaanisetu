"""Edge routing and pack management package for VaaniSetu S2S."""

from backend.edge.hardware_router import (
    FLAGSHIP_PACK_ID,
    MIDRANGE_LANGUAGES,
    DeviceTelemetry,
    ExecutionTier,
    HardwareRouter,
    RoutingDecision,
)

__all__ = [
    "DeviceTelemetry",
    "ExecutionTier",
    "FLAGSHIP_PACK_ID",
    "HardwareRouter",
    "MIDRANGE_LANGUAGES",
    "RoutingDecision",
]
