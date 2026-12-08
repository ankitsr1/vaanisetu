const VALID_BACKEND_RE = /^(?:wss|https):\/\/[a-z0-9][a-z0-9.-]{1,250}(?::\d{2,5})?$/i;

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

export function sanitizeBackendWsUrl(raw) {
  if (typeof raw !== "string") return "";
  const trimmed = raw.trim().replace(/\/+$/, "");
  if (!trimmed || trimmed.length > 256 || trimmed.includes("..")) {
    return "";
  }
  if (!VALID_BACKEND_RE.test(trimmed)) {
    return "";
  }
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    return "";
  }
  if (parsed.username || parsed.password || parsed.pathname !== "/" || parsed.search || parsed.hash) {
    return "";
  }
  if (isPrivateOrMetadataHost(parsed.hostname)) {
    return "";
  }
  if (trimmed.toLowerCase().startsWith("https://")) {
    return "wss://" + trimmed.slice("https://".length);
  }
  return trimmed;
}

function jsonHeaders() {
  return {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store, max-age=0",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
  };
}

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: jsonHeaders(),
  });
}

export async function onRequestGet(context) {
  const kv = context?.env?.VAANISETU_RUNTIME;
  if (!kv) {
    return new Response(
      JSON.stringify({
        backend_ws_url: "",
        updated_at: null,
        ephemeral_tunnel: false,
        source: "kv_unbound",
      }),
      { status: 200, headers: jsonHeaders() }
    );
  }

  let backendWsUrl = "";
  let updatedAt = null;
  try {
    const [rawUrl, rawUpdatedAt] = await Promise.all([
      kv.get("active_backend_ws"),
      kv.get("active_backend_updated_at"),
    ]);
    backendWsUrl = sanitizeBackendWsUrl(rawUrl ?? "");
    updatedAt =
      typeof rawUpdatedAt === "string" && rawUpdatedAt.trim().length > 0
        ? rawUpdatedAt.trim()
        : null;
  } catch {
    return new Response(
      JSON.stringify({
        backend_ws_url: "",
        updated_at: null,
        ephemeral_tunnel: false,
        source: "kv_error",
      }),
      { status: 200, headers: jsonHeaders() }
    );
  }

  let isEphemeral = false;
  try {
    if (backendWsUrl) {
      const host = new URL(backendWsUrl).hostname.toLowerCase();
      isEphemeral = host.endsWith(".trycloudflare.com");
    }
  } catch {
    backendWsUrl = "";
  }

  return new Response(
    JSON.stringify({
      backend_ws_url: backendWsUrl,
      updated_at: updatedAt,
      ephemeral_tunnel: isEphemeral,
      source: backendWsUrl ? "cloudflare_kv" : "empty",
    }),
    { status: 200, headers: jsonHeaders() }
  );
}
