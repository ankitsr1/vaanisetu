const ALLOWED_PROXY_HOST_RE = /^[a-z0-9][a-z0-9.-]{1,250}$/i;
const ALLOWED_ORIGINS = new Set([
  "https://vaanisetu.pages.dev",
  "https://bhashasetu-s2s.pages.dev",
  "https://www.quantummindnetwork.com",
  "http://localhost:8080",
  "http://127.0.0.1:8080",
]);

function isBlockedIpv4Octets(a, b, c = 0) {
  if (a === 10 || a === 127 || a === 0) return true;
  if (a === 100 && b >= 64 && b <= 127) return true;
  if (a === 169 && b === 254) return true;
  if (a === 192 && b === 168) return true;
  if (a === 192 && b === 0 && c === 0) return true;
  if (a === 198 && (b === 18 || b === 19)) return true;
  if (a === 172 && b >= 16 && b <= 31) return true;
  if (a >= 224) return true;
  return false;
}

function isPrivateOrMetadataHost(host) {
  const raw = String(host || "").toLowerCase();
  if (!raw || raw.endsWith(".")) return true;
  const h = raw.replace(/^\[|\]$/g, "").replace(/\.+$/, "");
  if (
    !h ||
    h === "localhost" ||
    h.endsWith(".localhost") ||
    h === "0.0.0.0" ||
    h === "::1" ||
    h === "::" ||
    h.startsWith("0:") ||
    h.startsWith("fe80:") ||
    h.startsWith("fec0:") ||
    h.startsWith("ff") ||
    h.startsWith("fc") ||
    h.startsWith("fd") ||
    h.startsWith("64:ff9b:") ||
    h.endsWith(".local") ||
    h.endsWith(".internal") ||
    h.endsWith(".arpa")
  ) {
    return true;
  }
  if (h.startsWith("::ffff:")) {
    const tail = h.slice(7);
    if (tail.includes(".")) return isPrivateOrMetadataHost(tail);
    const hexParts = tail.split(":");
    if (hexParts.length === 2 && hexParts.every((p) => /^[0-9a-f]{1,4}$/.test(p))) {
      const hi = Number.parseInt(hexParts[0], 16);
      const lo = Number.parseInt(hexParts[1], 16);
      return isBlockedIpv4Octets((hi >> 8) & 0xff, hi & 0xff, (lo >> 8) & 0xff);
    }
    return true;
  }
  if (h.startsWith("::")) {
    return true;
  }
  const parts = h.split(".").map((p) => Number(p));
  if (parts.length !== 4 || parts.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) {
    return false;
  }
  return isBlockedIpv4Octets(parts[0], parts[1], parts[2]);
}

const ALLOWED_HTTP_METHODS = new Set(["GET", "POST", "PUT", "DELETE", "OPTIONS", "HEAD"]);
const MAX_WORKER_BODY_BYTES = 16 * 1024 * 1024;
const FAILOVER_HTTP_STATUSES = new Set([502, 503, 530]);

export function resolveUpstreamBase(rawUrl, requestHost) {
  if (typeof rawUrl !== "string") return "";
  const trimmed = rawUrl.trim().replace(/\/+$/, "");
  if (!trimmed || trimmed.length > 256 || trimmed.includes("..")) return "";
  let parsed;
  try {
    parsed = new URL(trimmed.replace(/^wss:\/\//i, "https://").replace(/^ws:\/\//i, "http://"));
  } catch {
    return "";
  }
  const host = parsed.hostname.toLowerCase();
  if (
    parsed.protocol !== "https:" ||
    !ALLOWED_PROXY_HOST_RE.test(host) ||
    parsed.username ||
    parsed.password ||
    parsed.pathname !== "/" ||
    parsed.search ||
    parsed.hash
  ) {
    return "";
  }
  // Prevent proxy loops or internal SSRF
  if (
    host === requestHost.toLowerCase() ||
    host.endsWith(".workers.dev") ||
    host.endsWith(".pages.dev") ||
    isPrivateOrMetadataHost(host)
  ) {
    return "";
  }
  return `https://${parsed.host}`;
}

function corsHeaders(request) {
  const origin = request.headers.get("Origin") || "";
  const allowOrigin =
    ALLOWED_ORIGINS.has(origin) || /^https:\/\/[a-z0-9-]+\.(?:vaanisetu|bhashasetu-s2s)\.pages\.dev$/i.test(origin)
      ? origin
      : "https://vaanisetu.pages.dev";
  return {
    "Access-Control-Allow-Origin": allowOrigin,
    "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization, X-API-Key, X-VaaniSetu-Client-Id, X-Demo-Pin, Idempotency-Key, Upgrade, Connection",
    "Access-Control-Expose-Headers": "Server-Timing, X-Idempotency-Replay",
    "Cache-Control": "no-store, max-age=0",
    "Vary": "Origin",
    "X-Content-Type-Options": "nosniff",
  };
}

function jsonResponse(payload, status, request) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...corsHeaders(request),
    },
  });
}

async function resolveFallbackBase(env, kv, requestHost) {
  const kvFallback = kv ? await kv.get("fallback_origin_url") : "";
  const rawFallback = String(env.FALLBACK_ORIGIN_URL || kvFallback || "").trim();
  return rawFallback ? resolveUpstreamBase(rawFallback, requestHost) : "";
}

async function fetchUpstreamAttempt(targetBase, reqUrl, fwdHeaders, isUpgrade, method, bodySource) {
  const targetUrl = `${targetBase}${reqUrl.pathname}${reqUrl.search}`;
  const init = {
    method,
    headers: fwdHeaders,
    redirect: "manual",
  };
  if (!isUpgrade && method !== "GET" && method !== "HEAD" && bodySource !== null) {
    init.body = bodySource;
  }
  return fetch(targetUrl, init);
}

export default {
  async fetch(request, env) {
    const reqUrl = new URL(request.url);
    const reqMethod = (request.method || "GET").toUpperCase();
    const isCarrier = reqUrl.pathname.startsWith("/api/v1/telephony/");
    if (!ALLOWED_HTTP_METHODS.has(reqMethod)) {
      return jsonResponse({ error: "Method Not Allowed" }, 405, request);
    }
    if (reqMethod === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders(request) });
    }
    const rawCl = request.headers.get("Content-Length");
    if (rawCl !== null) {
      const contentLen = Number(rawCl);
      if (!Number.isFinite(contentLen) || contentLen < 0 || contentLen > MAX_WORKER_BODY_BYTES) {
        return jsonResponse({ error: "Payload Too Large" }, 413, request);
      }
    }

    const kv = env.VAANISETU_RUNTIME;
    const rawTarget = kv ? await kv.get("active_backend_ws") : "";
    const upstreamBase = resolveUpstreamBase(rawTarget, reqUrl.hostname);
    const fallbackBase = await resolveFallbackBase(env, kv, reqUrl.hostname);

    if (!upstreamBase && !fallbackBase) {
      return jsonResponse(
        {
          status: "offline",
          fixed_gateway: reqUrl.origin,
          detail: "No live GPU tunnel registered in VAANISETU_RUNTIME KV. Launch start_vaanisetu_gpu.bat.",
        },
        503,
        request,
      );
    }

    if (reqUrl.pathname === "/gateway/info") {
      const updatedAt = kv ? await kv.get("active_backend_updated_at") : null;
      return jsonResponse(
        {
          status: "ok",
          fixed_gateway: reqUrl.origin,
          upstream_configured: Boolean(upstreamBase || fallbackBase),
          fallback_configured: Boolean(fallbackBase),
          updated_at: updatedAt,
        },
        200,
        request,
      );
    }

    const fwdHeaders = new Headers(request.headers);
    for (const hName of [
      "host",
      "x-forwarded-for",
      "x-real-ip",
      "x-forwarded-host",
      "x-forwarded-proto",
      "x-vaanisetu-failover",
      "cookie",
      "cf-worker",
    ]) {
      fwdHeaders.delete(hName);
    }
    const edgeClientIp = (request.headers.get("CF-Connecting-IP") || "").replace(/[\r\n]+/g, "").trim();
    if (edgeClientIp && edgeClientIp.length <= 64) {
      fwdHeaders.set("X-Forwarded-For", edgeClientIp);
    }
    fwdHeaders.set("X-Forwarded-Host", reqUrl.hostname);

    const isUpgrade = (request.headers.get("Upgrade") || "").toLowerCase() === "websocket";
    const hasBody = !isUpgrade && request.method !== "GET" && request.method !== "HEAD";
    let clonedForFailover = null;
    if (upstreamBase && fallbackBase && hasBody) {
      try {
        clonedForFailover = request.clone();
      } catch {
        clonedForFailover = null;
      }
    }

    let upstreamResp = null;

    if (upstreamBase) {
      try {
        upstreamResp = await fetchUpstreamAttempt(
          upstreamBase,
          reqUrl,
          fwdHeaders,
          isUpgrade,
          reqMethod,
          hasBody ? request.body : null,
        );
      } catch {
        upstreamResp = null;
      }
    }

    const shouldFailover =
      Boolean(fallbackBase) &&
      !(isCarrier && upstreamBase) &&
      (!upstreamResp || FAILOVER_HTTP_STATUSES.has(upstreamResp.status));

    if (shouldFailover && (!hasBody || clonedForFailover !== null || !upstreamBase)) {
      const failoverHeaders = new Headers(fwdHeaders);
      failoverHeaders.set("X-VaaniSetu-Failover", "1");
      const failoverBody = hasBody
        ? (clonedForFailover ? clonedForFailover.body : request.body)
        : null;
      try {
        upstreamResp = await fetchUpstreamAttempt(
          fallbackBase,
          reqUrl,
          failoverHeaders,
          isUpgrade,
          reqMethod,
          failoverBody,
        );
      } catch {
        upstreamResp = null;
      }
    }

    if (!upstreamResp) {
      return jsonResponse(
        {
          error: "Upstream Sovereign GPU/Cloud backend unreachable",
          detail: "Upstream origin unavailable or timed out",
        },
        502,
        request,
      );
    }
    if (isUpgrade && upstreamResp.status === 101 && upstreamResp.webSocket) {
      return upstreamResp;
    }

    const outHeaders = new Headers(upstreamResp.headers);
    const cors = corsHeaders(request);
    for (const [k, v] of Object.entries(cors)) {
      outHeaders.set(k, v);
    }
    outHeaders.set("Vary", "Origin");
    return new Response(upstreamResp.body, {
      status: upstreamResp.status,
      statusText: upstreamResp.statusText,
      headers: outHeaders,
    });
  },
};
