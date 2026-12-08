import { toHttpUrl } from './apiClient';

export interface WarmRttResult {
  ok: boolean;
  rttMs: number;
  coldRttMs: number | null;
  warmSamplesMs: number[];
  serverTimingMs: number | null;
  warmReady: boolean | null;
  platformVersion?: string;
}

export function parseServerTimingMs(headerValue: string | null): number | null {
  if (!headerValue) return null;
  const match = /(?:^|,)\s*app\s*;\s*dur\s*=\s*([0-9]+(?:\.[0-9]+)?)/i.exec(headerValue);
  if (!match) return null;
  const parsed = Number(match[1]);
  return Number.isFinite(parsed) && parsed >= 0 ? Math.round(parsed * 100) / 100 : null;
}

async function singleHealthFetch(
  healthUrl: string,
  signal?: AbortSignal,
  timeoutMs = 4500,
): Promise<{
  ok: boolean;
  rttMs: number;
  serverTimingMs: number | null;
  warmReady: boolean | null;
  platformVersion?: string;
}> {
  if (signal?.aborted) {
    return { ok: false, rttMs: 0, serverTimingMs: null, warmReady: null };
  }
  const ctrl = new AbortController();
  const onAbort = () => ctrl.abort();
  signal?.addEventListener('abort', onAbort, { once: true });
  const timer = globalThis.setTimeout(() => ctrl.abort(), timeoutMs);
  const t0 = typeof performance !== 'undefined' ? performance.now() : Date.now();
  try {
    const resp = await fetch(healthUrl, {
      cache: 'no-store',
      signal: ctrl.signal,
    });
    const elapsed = Math.max(
      1,
      Math.round((typeof performance !== 'undefined' ? performance.now() : Date.now()) - t0),
    );
    if (!resp.ok) {
      return { ok: false, rttMs: 0, serverTimingMs: null, warmReady: null };
    }
    const serverTimingMs = parseServerTimingMs(resp.headers.get('Server-Timing'));
    const body = (await resp.json()) as {
      status?: string;
      platform_version?: string;
      warm_ready?: boolean;
    };
    return {
      ok: body.status === 'ok',
      rttMs: elapsed,
      serverTimingMs,
      warmReady: typeof body.warm_ready === 'boolean' ? body.warm_ready : null,
      platformVersion: body.platform_version,
    };
  } catch {
    return { ok: false, rttMs: 0, serverTimingMs: null, warmReady: null };
  } finally {
    globalThis.clearTimeout(timer);
    signal?.removeEventListener('abort', onAbort);
  }
}

/**
 * Measure warm HTTP/2 RTT by discarding the first cold TLS/QUIC/Worker handshake
 * probe and taking the minimum of two subsequent warm keep-alive probes.
 */
export async function measureWarmHealthRtt(
  wsOrHttp: string,
  signal?: AbortSignal,
): Promise<WarmRttResult> {
  const httpBase = toHttpUrl(wsOrHttp);
  if (!httpBase || signal?.aborted) {
    return {
      ok: false,
      rttMs: 0,
      coldRttMs: null,
      warmSamplesMs: [],
      serverTimingMs: null,
      warmReady: null,
    };
  }
  const healthUrl = `${httpBase}/health`;

  const cold = await singleHealthFetch(healthUrl, signal);
  if (signal?.aborted) {
    return {
      ok: false,
      rttMs: 0,
      coldRttMs: cold.ok ? cold.rttMs : null,
      warmSamplesMs: [],
      serverTimingMs: cold.serverTimingMs,
      warmReady: cold.warmReady,
      platformVersion: cold.platformVersion,
    };
  }

  const warmSamples: number[] = [];
  let latestServerTiming = cold.serverTimingMs;
  let latestWarmReady = cold.warmReady;
  let latestVersion = cold.platformVersion;

  for (let i = 0; i < 2; i += 1) {
    if (signal?.aborted) break;
    const sample = await singleHealthFetch(healthUrl, signal);
    if (sample.ok) {
      warmSamples.push(sample.rttMs);
      if (sample.serverTimingMs !== null) latestServerTiming = sample.serverTimingMs;
      if (sample.warmReady !== null) latestWarmReady = sample.warmReady;
      if (sample.platformVersion) latestVersion = sample.platformVersion;
    }
  }

  if (warmSamples.length > 0) {
    return {
      ok: true,
      rttMs: Math.min(...warmSamples),
      coldRttMs: cold.ok ? cold.rttMs : null,
      warmSamplesMs: warmSamples,
      serverTimingMs: latestServerTiming,
      warmReady: latestWarmReady,
      platformVersion: latestVersion,
    };
  }

  if (cold.ok) {
    return {
      ok: true,
      rttMs: cold.rttMs,
      coldRttMs: cold.rttMs,
      warmSamplesMs: [],
      serverTimingMs: cold.serverTimingMs,
      warmReady: cold.warmReady,
      platformVersion: cold.platformVersion,
    };
  }

  return {
    ok: false,
    rttMs: 0,
    coldRttMs: null,
    warmSamplesMs: [],
    serverTimingMs: null,
    warmReady: null,
  };
}
