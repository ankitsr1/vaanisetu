const VALID_BACKEND_RE = /^(?:wss|https):\/\/[a-z0-9.-]+(?::\d{1,5})?$/i;

function sanitizeBackendWsUrl(raw) {
  if (typeof raw !== "string") return "";
  const trimmed = raw.trim().replace(/\/+$/, "");
  if (!trimmed || trimmed.length > 256 || trimmed.includes("..")) {
    return "";
  }
  if (!VALID_BACKEND_RE.test(trimmed)) {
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
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "X-Content-Type-Options": "nosniff",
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
