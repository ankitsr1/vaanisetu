const FALLBACK_API_ORIGIN = 'https://vaanisetu-api.hukum-ki-tikki.workers.dev';

function normalizeOrigin(raw: string | undefined): string {
  const trimmed = String(raw || '').trim().replace(/\/+$/, '');
  if (!trimmed) return FALLBACK_API_ORIGIN;
  if (/^https:\/\/[a-z0-9][a-z0-9.-]{1,250}(?::\d{2,5})?$/i.test(trimmed)) {
    return trimmed;
  }
  return FALLBACK_API_ORIGIN;
}

const envOrigin = (import.meta as ImportMeta & { env?: Record<string, string | undefined> }).env?.VITE_VAANISETU_API_ORIGIN;

export const DEFAULT_PUBLIC_API_HTTP = normalizeOrigin(envOrigin);
export const DEFAULT_PUBLIC_API_WS = `wss://${DEFAULT_PUBLIC_API_HTTP.slice('https://'.length)}`;
