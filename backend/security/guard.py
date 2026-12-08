"""Cybersecurity controls: Origin allowlist, optional API key, rate limits & frame caps."""

from __future__ import annotations

import hmac
import ipaddress
import os
import re
import socket
import threading
import time
from collections import defaultdict, deque
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, Request, WebSocket

DEMO_HTML_SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; connect-src 'self' ws: wss:; frame-ancestors 'none'"
    ),
}
_PAGES_PREVIEW_HOST_RE = re.compile(
    r"^[a-z0-9-]{1,63}\.(?:vaanisetu|bhashasetu-s2s)\.pages\.dev$"
)

DEFAULT_ALLOWED_ORIGINS: tuple[str, ...] = (
    "https://vaanisetu.pages.dev",
    "https://bhashasetu-s2s.pages.dev",
    "https://www.quantummindnetwork.com",
    "https://quantummindnetwork.com",
    "http://localhost",
    "http://127.0.0.1",
)
MAX_WS_BINARY_FRAME_BYTES = 262_144  # 256 KiB cap prevents large-frame memory DoS
MAX_WS_TEXT_FRAME_BYTES = 65_536  # 64 KiB JSON control frame cap
MAX_JSON_BODY_BYTES = 1 * 1024 * 1024  # 1 MiB JSON request cap (Memory-DoS guard)
MAX_UPLOAD_BODY_BYTES = 16 * 1024 * 1024  # 16 MiB multipart cap (15 MiB payload + headers)
MAX_JSON_NESTING_DEPTH = 8
MAX_CONCURRENT_WS_SESSIONS_DEFAULT = 32
MAX_WS_PER_IP_DEFAULT = 4

_TRUSTED_PROXY_NETWORKS_V4 = (
    ipaddress.IPv4Network("127.0.0.0/8"),
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv4Network("100.64.0.0/10"),
    ipaddress.IPv4Network("169.254.0.0/16"),
)
_TRUSTED_PROXY_NETWORKS_V6 = (
    ipaddress.IPv6Network("::1/128"),
    ipaddress.IPv6Network("fc00::/7"),
    ipaddress.IPv6Network("fe80::/10"),
)
_BLOCKED_OUTBOUND_V4_EXTRA = (
    ipaddress.IPv4Network("0.0.0.0/8"),
    ipaddress.IPv4Network("192.0.0.0/24"),
    ipaddress.IPv4Network("198.18.0.0/15"),
    ipaddress.IPv4Network("224.0.0.0/4"),
    ipaddress.IPv4Network("240.0.0.0/4"),
)
_BLOCKED_OUTBOUND_V6_EXTRA = (
    ipaddress.IPv6Network("64:ff9b::/96"),
    ipaddress.IPv6Network("64:ff9b:1::/48"),
    ipaddress.IPv6Network("fec0::/10"),
    ipaddress.IPv6Network("ff00::/8"),
)


def _unwrap_ipv4_embedded_v6(
    addr: ipaddress.IPv6Address,
) -> ipaddress.IPv4Address | None:
    """Return embedded IPv4 for ::ffff:0:0/96 or deprecated ::/96 IPv4-compatible literals."""
    if addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    packed = addr.packed
    if packed[:12] == b"\x00" * 12 and addr not in {
        ipaddress.IPv6Address("::"),
        ipaddress.IPv6Address("::1"),
    }:
        return ipaddress.IPv4Address(packed[12:])
    return None


def _is_blocked_outbound_ip(
    addr: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_loopback: bool,
) -> bool:
    """Return True if an IP literal or resolved address points to internal/non-public space."""
    if isinstance(addr, ipaddress.IPv6Address):
        embedded = _unwrap_ipv4_embedded_v6(addr)
        if embedded is not None:
            return _is_blocked_outbound_ip(embedded, allow_loopback=False)
        if any(addr in net for net in _BLOCKED_OUTBOUND_V6_EXTRA):
            return True
        if any(addr in net for net in _TRUSTED_PROXY_NETWORKS_V6):
            if allow_loopback and addr.is_loopback:
                return False
            return True
        return (
            addr.is_multicast
            or addr.is_unspecified
            or addr.is_link_local
            or addr.is_site_local
            or addr.is_private
            or (addr.is_loopback and not allow_loopback)
        )
    if any(addr in net for net in _BLOCKED_OUTBOUND_V4_EXTRA):
        return True
    if any(addr in net for net in _TRUSTED_PROXY_NETWORKS_V4):
        if allow_loopback and addr.is_loopback:
            return False
        return True
    return (
        addr.is_multicast
        or addr.is_unspecified
        or addr.is_link_local
        or addr.is_private
        or addr.is_reserved
        or (addr.is_loopback and not allow_loopback)
    )


def _parse_normalized_ip(raw: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Parse an IPv4/IPv6 literal, unwrapping ::ffff: IPv4-mapped addresses."""
    cleaned = raw.strip().strip("[]").split("%", 1)[0].strip()
    if not cleaned:
        return None
    try:
        parsed = ipaddress.ip_address(cleaned)
    except ValueError:
        return None
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        return parsed.ipv4_mapped
    return parsed


def _is_trusted_proxy_peer(peer_host: str) -> bool:
    """Return True only when the socket peer is a loopback, link-local, or private proxy."""
    peer_norm = peer_host.strip().lower()
    if peer_norm in {"", "localhost", "testclient"}:
        return True
    parsed = _parse_normalized_ip(peer_norm)
    if isinstance(parsed, ipaddress.IPv4Address):
        return any(parsed in net for net in _TRUSTED_PROXY_NETWORKS_V4)
    if isinstance(parsed, ipaddress.IPv6Address):
        return any(parsed in net for net in _TRUSTED_PROXY_NETWORKS_V6)
    return False


def is_safe_outbound_http_url(endpoint: str) -> bool:
    """Allow loopback HTTP or non-private, non-metadata, non-rebinding HTTPS outbound URLs only."""
    try:
        parsed = urlparse(endpoint.strip())
    except ValueError:
        return False
    scheme = parsed.scheme.lower()
    raw_host = (parsed.hostname or "").strip().lower()
    if not raw_host or raw_host.endswith(".") or scheme not in {"http", "https"}:
        return False
    if parsed.username or parsed.password:
        return False
    host = raw_host.strip("[]")
    if (
        host in {"metadata.google.internal", "metadata", "0.0.0.0", "::"}
        or host.endswith((".local", ".internal", ".arpa"))
    ):
        return False
    try:
        raw_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(
            host.split("%", 1)[0]
        )
    except ValueError:
        raw_ip = None

    is_embedded_v6 = (
        isinstance(raw_ip, ipaddress.IPv6Address) and _unwrap_ipv4_embedded_v6(raw_ip) is not None
    )
    is_loopback = host in {"localhost", "127.0.0.1", "::1"} or (
        raw_ip is not None and not is_embedded_v6 and raw_ip.is_loopback
    )
    if raw_ip is not None:
        if _is_blocked_outbound_ip(raw_ip, allow_loopback=is_loopback):
            return False
    elif not is_loopback:
        # Guard external hostnames against DNS rebinding into private/metadata/loopback space
        try:
            addr_infos = socket.getaddrinfo(host, None)
        except OSError:
            addr_infos = []
        for info in addr_infos:
            resolved_raw = str(info[4][0]).split("%", 1)[0]
            try:
                resolved_ip = ipaddress.ip_address(resolved_raw)
            except ValueError:
                continue
            if _is_blocked_outbound_ip(resolved_ip, allow_loopback=False):
                return False
    return not (scheme == "http" and not is_loopback)
DEFAULT_WS_IDLE_TIMEOUT_SEC = 90.0
DEFAULT_WS_MAX_SESSION_SEC = 300.0
DEFAULT_WARMUP_PER_MIN_LIMIT = 4
DEFAULT_WS_STARTS_PER_HOUR_LIMIT = 12


def assert_https_url(url: str) -> str:
    """Enforce strict HTTPS CDN URLs for all downloadable packs."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Pack URL must use valid HTTPS scheme: {url!r}")
    return cleaned


def assert_max_json_depth(
    value: Any, *, max_depth: int = MAX_JSON_NESTING_DEPTH, _depth: int = 0
) -> Any:
    """Reject deeply nested JSON objects/arrays that trigger stack or memory DoS."""
    if _depth > max_depth:
        raise ValueError(f"Nested payload exceeds maximum depth of {max_depth}")
    if isinstance(value, dict):
        if len(value) > 256:
            raise ValueError("JSON object exceeds 256-key structural limit")
        for v in value.values():
            assert_max_json_depth(v, max_depth=max_depth, _depth=_depth + 1)
    elif isinstance(value, list):
        if len(value) > 256:
            raise ValueError("JSON array exceeds 256-item structural limit")
        for item in value:
            assert_max_json_depth(item, max_depth=max_depth, _depth=_depth + 1)
    return value


class SlidingWindowRateLimiter:
    """Thread-safe per-client-IP sliding-window HTTP rate limiter."""

    def __init__(self, *, max_requests: int = 60, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client_key: str) -> bool:
        """Return True if client_key is within quota; record timestamp atomically."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if len(self._events) > 256:
                stale_keys = [
                    k for k, evq in self._events.items() if not evq or evq[-1] < cutoff
                ]
                for k in stale_keys:
                    del self._events[k]
            q = self._events[client_key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False
            q.append(now)
            return True


@dataclass(frozen=True)
class TokenBucketPolicy:
    """Capacity and sustained refill rate (tokens/sec) for one HTTP route class."""

    capacity: float
    refill_per_sec: float


@dataclass(frozen=True)
class RateLimitDecision:
    """Outcome of a single adaptive token-bucket rate-limit check."""

    allowed: bool
    route_class: str
    remaining: float
    capacity: float
    retry_after_sec: float


DEFAULT_ROUTE_CLASS_POLICIES: dict[str, TokenBucketPolicy] = {
    "heavy_doc": TokenBucketPolicy(capacity=12.0, refill_per_sec=12.0 / 60.0),
    "lightweight_tts": TokenBucketPolicy(capacity=120.0, refill_per_sec=120.0 / 60.0),
    "studio_translate": TokenBucketPolicy(capacity=120.0, refill_per_sec=120.0 / 60.0),
    "lightweight_qa": TokenBucketPolicy(capacity=90.0, refill_per_sec=90.0 / 60.0),
    "default": TokenBucketPolicy(capacity=60.0, refill_per_sec=60.0 / 60.0),
}


class AdaptiveTokenBucketRateLimiter:
    """Per-(route_class, client_key) token-bucket rate limiter isolating heavy uploads from TTS."""

    def __init__(
        self,
        *,
        policies: Mapping[str, TokenBucketPolicy] | None = None,
    ) -> None:
        merged = dict(DEFAULT_ROUTE_CLASS_POLICIES)
        if policies:
            merged.update(policies)
        self.policies = merged
        self._lock = threading.Lock()
        # (route_class, client_key) -> [tokens, last_refill_monotonic]
        self._buckets: dict[tuple[str, str], list[float]] = {}

    def _policy_for(self, route_class: str) -> TokenBucketPolicy:
        return self.policies.get(route_class, self.policies["default"])

    def _evict_stale_locked(self, now: float) -> None:
        stale: list[tuple[str, str]] = []
        for bkey, (tokens, last_ts) in self._buckets.items():
            pol = self._policy_for(bkey[0])
            refilled = tokens + max(0.0, now - last_ts) * pol.refill_per_sec
            if refilled >= pol.capacity:
                stale.append(bkey)
        for bkey in stale:
            del self._buckets[bkey]

    def check(
        self, client_key: str, *, route_class: str = "default", cost: float = 1.0
    ) -> RateLimitDecision:
        """Consume ``cost`` tokens from ``(route_class, client_key)`` atomically."""
        policy = self._policy_for(route_class)
        now = time.monotonic()
        bucket_key = (route_class, client_key)
        spend = max(0.0, float(cost))
        with self._lock:
            if len(self._buckets) > 256:
                self._evict_stale_locked(now)
            state = self._buckets.get(bucket_key)
            if state is None:
                tokens = policy.capacity
                last_ts = now
            else:
                tokens, last_ts = state
                elapsed = max(0.0, now - last_ts)
                tokens = min(policy.capacity, tokens + elapsed * policy.refill_per_sec)
                last_ts = now

            if tokens + 1e-9 >= spend:
                remaining = max(0.0, tokens - spend)
                self._buckets[bucket_key] = [remaining, last_ts]
                return RateLimitDecision(
                    allowed=True,
                    route_class=route_class,
                    remaining=round(remaining, 3),
                    capacity=policy.capacity,
                    retry_after_sec=0.0,
                )

            self._buckets[bucket_key] = [tokens, last_ts]
            deficit = max(0.0, spend - tokens)
            retry_after = (
                deficit / policy.refill_per_sec if policy.refill_per_sec > 0 else 60.0
            )
            return RateLimitDecision(
                allowed=False,
                route_class=route_class,
                remaining=round(max(0.0, tokens), 3),
                capacity=policy.capacity,
                retry_after_sec=round(retry_after, 2),
            )

    def allow(
        self, client_key: str, *, route_class: str = "default", cost: float = 1.0
    ) -> bool:
        """Return True when the caller has sufficient token budget for ``route_class``."""
        return self.check(client_key, route_class=route_class, cost=cost).allowed


class SessionAdmissionGuard:
    """Bound global and per-IP concurrent WebSocket sessions to prevent exhaustion."""

    def __init__(
        self,
        *,
        max_sessions: int = MAX_CONCURRENT_WS_SESSIONS_DEFAULT,
        max_per_ip: int = MAX_WS_PER_IP_DEFAULT,
    ) -> None:
        self.max_sessions = max_sessions
        self.max_per_ip = max_per_ip
        self._lock = threading.Lock()
        self._active = 0
        self._per_ip: dict[str, int] = defaultdict(int)

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._active

    def active_for_ip(self, client_ip: str) -> int:
        with self._lock:
            return self._per_ip.get(client_ip, 0)

    def try_acquire(self, client_ip: str = "global") -> bool:
        with self._lock:
            if self._active >= self.max_sessions:
                return False
            ip_count = self._per_ip.get(client_ip, 0)
            if client_ip != "global" and ip_count >= self.max_per_ip:
                return False
            self._active += 1
            self._per_ip[client_ip] = ip_count + 1
            return True

    def release(self, client_ip: str = "global") -> None:
        with self._lock:
            self._active = max(0, self._active - 1)
            cur = self._per_ip.get(client_ip, 0)
            if cur <= 1:
                self._per_ip.pop(client_ip, None)
            else:
                self._per_ip[client_ip] = cur - 1


class ConcurrentStreamGuard:
    """O(1) thread-safe per-IP & global admission limiter for long-lived SSE streams (CWE-400)."""

    def __init__(self, max_total: int = 16, max_per_ip: int = 3) -> None:
        self._lock = threading.Lock()
        self._max_total = max(1, int(max_total))
        self._max_per_ip = max(1, int(max_per_ip))
        self._total = 0
        self._per_ip: dict[str, int] = {}

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._total

    def active_for_ip(self, client_ip: str) -> int:
        key = (client_ip or "unknown").strip() or "unknown"
        with self._lock:
            return self._per_ip.get(key, 0)

    def acquire(self, client_ip: str) -> bool:
        key = (client_ip or "unknown").strip() or "unknown"
        with self._lock:
            cur = self._per_ip.get(key, 0)
            if self._total >= self._max_total or cur >= self._max_per_ip:
                return False
            self._total += 1
            self._per_ip[key] = cur + 1
            return True

    def release(self, client_ip: str) -> None:
        key = (client_ip or "unknown").strip() or "unknown"
        with self._lock:
            cur = self._per_ip.get(key, 0)
            if cur <= 1:
                self._per_ip.pop(key, None)
            else:
                self._per_ip[key] = cur - 1
            self._total = max(0, self._total - 1)


class SecurityPolicy:
    """Origin allowlist and optional bearer/query API key validator."""

    def __init__(
        self,
        *,
        allowed_origins: tuple[str, ...] | None = None,
        api_key: str | None = None,
        require_origin: bool = False,
        max_binary_frame_bytes: int = MAX_WS_BINARY_FRAME_BYTES,
        ws_idle_timeout_sec: float | None = None,
        ws_max_session_sec: float | None = None,
    ) -> None:
        if allowed_origins is not None:
            self.allowed_origins = tuple(
                o.strip().rstrip("/") for o in allowed_origins if o.strip()
            )
        else:
            env_origins = os.environ.get("ALLOWED_ORIGINS", "").strip()
            if env_origins:
                self.allowed_origins = tuple(
                    o.strip().rstrip("/") for o in env_origins.split(",") if o.strip()
                )
            else:
                self.allowed_origins = DEFAULT_ALLOWED_ORIGINS

        self.api_key = (
            api_key if api_key is not None else os.environ.get("S2S_API_KEY", "")
        ).strip()
        self.require_origin = require_origin or os.environ.get("S2S_REQUIRE_ORIGIN", "0") == "1"
        self.max_binary_frame_bytes = max_binary_frame_bytes
        self.ws_idle_timeout_sec = (
            ws_idle_timeout_sec
            if ws_idle_timeout_sec is not None
            else float(os.environ.get("WS_IDLE_TIMEOUT_SEC", str(DEFAULT_WS_IDLE_TIMEOUT_SEC)))
        )
        raw_max_session = os.environ.get("WS_MAX_SESSION_SEC", str(DEFAULT_WS_MAX_SESSION_SEC))
        self.ws_max_session_sec = (
            ws_max_session_sec
            if ws_max_session_sec is not None
            else float(raw_max_session)
        )

    def _is_explicitly_trusted_origin(self, origin: str) -> bool:
        """Check HTTP Origin against allowlist, Cloudflare Pages previews, or localhost."""
        norm = origin.strip().rstrip("/")
        if norm in self.allowed_origins or norm == "https://quantummindnetwork.com":
            return True
        parsed = urlparse(norm)
        host = (parsed.hostname or "").lower()
        if parsed.scheme in {"http", "https"} and host in {"localhost", "127.0.0.1"}:
            return True
        return (
            parsed.scheme == "https"
            and parsed.port is None
            and bool(_PAGES_PREVIEW_HOST_RE.match(host))
        )

    def is_origin_allowed(self, origin: str | None) -> bool:
        """Validate Origin against allowlist, preview Pages subdomains, and localhost ports."""
        if not origin:
            return not self.require_origin
        return self._is_explicitly_trusted_origin(origin)

    def is_api_key_valid(self, provided_key: str | None) -> bool:
        """Verify S2S_API_KEY in constant time when configured (open if unset)."""
        if not self.api_key:
            return True
        if not provided_key:
            return False
        return hmac.compare_digest(provided_key.strip(), self.api_key)

    @staticmethod
    def extract_client_ip(conn: Request | WebSocket) -> str:
        """Extract canonical validated client IP, trusting proxy headers only from local proxies."""
        client = getattr(conn, "client", None)
        peer_host = str(getattr(client, "host", None) or "").strip() if client is not None else ""
        if _is_trusted_proxy_peer(peer_host):
            cf_ip = _parse_normalized_ip(conn.headers.get("cf-connecting-ip", ""))
            if cf_ip is not None:
                return str(cf_ip)[:64]
            forwarded = conn.headers.get("x-forwarded-for", "")
            if forwarded:
                first_hop = _parse_normalized_ip(forwarded.split(",", 1)[0])
                if first_hop is not None:
                    return str(first_hop)[:64]
        peer_ip = _parse_normalized_ip(peer_host)
        if peer_ip is not None:
            return str(peer_ip)[:64]
        return peer_host[:64] if peer_host else "unknown"

    @staticmethod
    def extract_key_from_request(request: Request) -> str | None:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return (
            request.headers.get("x-api-key")
            or request.query_params.get("api_key")
            or request.query_params.get("token")
        )

    @staticmethod
    def extract_key_from_ws(websocket: WebSocket) -> str | None:
        auth = websocket.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return (
            websocket.headers.get("x-api-key")
            or websocket.query_params.get("api_key")
            or websocket.query_params.get("token")
        )

    def validate_warmup_access(self, request: Request) -> tuple[bool, str]:
        """Require trusted non-empty Origin on GET /warmup unless valid S2S_API_KEY is supplied."""
        provided_key = self.extract_key_from_request(request)
        if self.api_key and provided_key:
            if hmac.compare_digest(provided_key.strip(), self.api_key):
                return True, ""
            return False, "Unauthorized: invalid S2S API key"
        origin = request.headers.get("origin")
        if not origin or not origin.strip():
            return False, "Forbidden: missing Origin header on GPU warmup"
        # Explicitly check non-empty origin allowlist regardless of require_origin flag.
        if self._is_explicitly_trusted_origin(origin):
            return True, ""
        return False, f"Forbidden HTTP Origin for GPU warmup: {origin!r}"

    def validate_ws_handshake(self, websocket: WebSocket) -> tuple[bool, str]:
        """Validate WebSocket Origin and optional API key before upgrade/processing."""
        origin = websocket.headers.get("origin")
        if not self.is_origin_allowed(origin):
            return False, f"Forbidden WebSocket Origin: {origin!r}"
        key = self.extract_key_from_ws(websocket)
        if not self.is_api_key_valid(key):
            return False, "Unauthorized: invalid or missing S2S API key"
        return True, ""

    def validate_http_key(self, request: Request) -> bool:
        """Validate API key for protected HTTP mutation routes when S2S_API_KEY is set."""
        return self.is_api_key_valid(self.extract_key_from_request(request))

    def enforce_http_guard(
        self,
        request: Request,
        *,
        rate_limiter: SlidingWindowRateLimiter | AdaptiveTokenBucketRateLimiter | None = None,
        key_prefix: str = "",
        route_class: str = "default",
        rate_detail: str = "Rate limit exceeded",
    ) -> str:
        """Enforce Origin allowlist, API key auth, and rate limit checks on HTTP endpoints."""
        origin = request.headers.get("origin")
        if not self.is_origin_allowed(origin):
            raise HTTPException(status_code=403, detail=f"Forbidden HTTP Origin: {origin!r}")
        if not self.validate_http_key(request):
            raise HTTPException(status_code=401, detail="Invalid or missing S2S API key")
        client_ip = self.extract_client_ip(request)
        if rate_limiter is not None:
            bucket_key = f"{key_prefix}:{client_ip}" if key_prefix else client_ip
            if isinstance(rate_limiter, AdaptiveTokenBucketRateLimiter):
                decision = rate_limiter.check(bucket_key, route_class=route_class)
                if not decision.allowed:
                    raise HTTPException(
                        status_code=429,
                        detail=rate_detail or f"Rate limit exceeded for {route_class}",
                        headers={"Retry-After": str(max(1, round(decision.retry_after_sec)))},
                    )
            elif not rate_limiter.allow(bucket_key):
                raise HTTPException(status_code=429, detail=rate_detail)
        return client_ip
