import { consumeSseStreamCleanly } from './sseCleanReader';
import type { MedicineCandidate, OpdResult, OpdReview } from './opdPrescription';

export interface SmartFrameAnchor {
  anchor_id: string;
  bbox: [number, number, number, number];
  source_text: string;
  translated_text: string;
  confidence: number;
  z_depth_m: number;
}

export interface SmartFrameAnalysisResponse {
  scenario: string;
  scene_type?: string;
  detected_format: string;
  document_type?: string;
  target_lang: string;
  target_language_name: string;
  ocr_engine: string;
  gpu_engine_used?: string;
  objects: Array<{ object_id: string; label: string; confidence: number; bbox: [number, number, number, number] }>;
  ocr_anchors: SmartFrameAnchor[];
  spatial_cues: Array<{ cue_id: string; severity: string; title: string; detail: string }>;
  scene_summary: string;
  translated_summary: string;
  redacted_count: number;
  redacted?: boolean;
  translate_enabled?: boolean;
  resolved_category?: {
    slug: string;
    label: string;
    schema_fields?: string[];
    is_builtin?: boolean;
    is_newly_created?: boolean;
    usage_count?: number;
  };
  extracted_data?: Record<string, unknown>;
  missing_fields?: string[];
  missing_details?: Array<{ field: string; label: string; reason: string }>;
  clean_plain_text?: string;
  original_plain_text?: string;
  dropped_garbage_count?: number;
  low_dpi_note?: string | null;
  was_auto_cropped?: boolean;
  cropped_preview_b64?: string;
  contextual_grounding?: string;
  image_quality?: Record<string, unknown>;
  ar_cog_sync_log?: Array<{ tag: string; msg: string }>;
  stage_ms: { preprocess_ms?: number; enhance_ms?: number; detect_ms?: number; ocr_ms?: number; mt_ms?: number; total_ms: number };
  audio_wav_b64?: string;
  bytes_stored_on_disk: number;
}

export interface SmartFrameMeshResponse {
  question: string;
  target_lang: string;
  target_language_name: string;
  grounded: boolean;
  answer: string;
  answer_source: string;
  quotes: string[];
  scenario: string;
  action_badge: string;
  audio_wav_b64?: string;
  bytes_stored_on_disk: number;
  processing_ms: number;
}

export interface RuntimeConfigJson {
  backend_ws_url?: string;
  backendUrl?: string;
  updated_at?: string | null;
  ephemeral_tunnel?: boolean;
  source?: string;
}

export interface ResolvedBackend {
  wsUrl: string;
  httpUrl: string;
  rttMs: number;
  source: string;
  platformVersion?: string;
}

export interface SpeechPreferences {
  default_output_lang: string;
  hometown_label: string;
  voice_persona: string;
  pitch: number;
  pace: number;
  asr_mode: string;
  domain: string;
  tone: string;
  visuals_3d_mode: 'on' | 'lite';
  prefs_schema_version: number;
}

export const STORAGE_KEYS = {
  backendWsOverride: 'vaanisetu.backend_ws',
  legacyFlutterBackend: 'flutter.vaanisetu.backend_ws',
  theme: 'vaanisetu.theme',
  visuals3d: 'vaanisetu.visuals_3d',
  targetLang: 'vaanisetu.target_lang',
  hometown: 'vaanisetu.hometown',
  asrMode: 'vaanisetu.asr_mode',
  schemaVersion: 'vaanisetu.prefs_schema_version',
  clientId: 'vaanisetu.client_id',
} as const;

import { DEFAULT_PUBLIC_API_HTTP, DEFAULT_PUBLIC_API_WS } from './runtimeOrigin';

export function toHttpUrl(wsOrHttp: string): string {
  const clean = wsOrHttp.trim().replace(/\/+$/, '');
  if (clean.startsWith('wss://')) return 'https://' + clean.slice(6);
  if (clean.startsWith('ws://')) return 'http://' + clean.slice(5);
  return clean;
}

export function toWsUrl(wsOrHttp: string): string {
  const clean = wsOrHttp.trim().replace(/\/+$/, '');
  if (clean.startsWith('https://')) return 'wss://' + clean.slice(8);
  if (clean.startsWith('http://')) return 'ws://' + clean.slice(7);
  return clean;
}

export const FIXED_WORKER_GATEWAY_WS = DEFAULT_PUBLIC_API_WS;
export const FIXED_WORKER_GATEWAY_HTTP = DEFAULT_PUBLIC_API_HTTP;

export function isEphemeralTunnel(url: string): boolean {
  return url.toLowerCase().includes('.trycloudflare.com');
}

function isBlockedIpv4Octets(a: number, b: number, c = 0): boolean {
  if (a === 10 || a === 127 || a === 0) return true;
  if (a === 100 && b >= 64 && b <= 127) return true; // CGNAT RFC 6598
  if (a === 169 && b === 254) return true; // Cloud instance metadata SSRF block
  if (a === 192 && b === 168) return true;
  if (a === 192 && b === 0 && c === 0) return true; // RFC 6890 IETF protocol assignments
  if (a === 198 && (b === 18 || b === 19)) return true; // RFC 2544 benchmarking
  if (a === 172 && b >= 16 && b <= 31) return true;
  if (a >= 224) return true; // Multicast & reserved 224.0.0.0/3
  return false;
}

function isBlockedPrivateIp(host: string): boolean {
  const h = host.toLowerCase().replace(/^\[|\]$/g, '').replace(/\.+$/, '');
  if (
    !h ||
    h === 'localhost' ||
    h.endsWith('.localhost') ||
    h.endsWith('.local') ||
    h.endsWith('.internal') ||
    h.endsWith('.arpa') ||
    h === '0.0.0.0' ||
    h === '::1' ||
    h === '::' ||
    h.startsWith('0:') ||
    h.startsWith('fe80:') ||
    h.startsWith('fec0:') ||
    h.startsWith('ff') ||
    h.startsWith('fc') ||
    h.startsWith('fd') ||
    h.startsWith('64:ff9b:')
  ) {
    return true;
  }
  if (h.startsWith('::ffff:')) {
    const tail = h.slice(7);
    if (tail.includes('.')) {
      return isBlockedPrivateIp(tail);
    }
    const hexParts = tail.split(':');
    if (hexParts.length === 2 && hexParts.every((p) => /^[0-9a-f]{1,4}$/.test(p))) {
      const hi = Number.parseInt(hexParts[0], 16);
      const lo = Number.parseInt(hexParts[1], 16);
      return isBlockedIpv4Octets((hi >> 8) & 0xff, hi & 0xff, (lo >> 8) & 0xff);
    }
    return true;
  }
  if (h.startsWith('::')) {
    return true; // Deprecated IPv4-compatible ::/96 and unspecified prefixes
  }
  const parts = h.split('.').map((p) => Number(p));
  if (parts.length !== 4 || parts.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) {
    return false;
  }
  return isBlockedIpv4Octets(parts[0], parts[1], parts[2]);
}

export function validateBackendUrl(raw: string): string | null {
  const cleaned = raw.trim().replace(/^"|"$/g, '');
  if (!cleaned) return null;
  let parsed: URL;
  try {
    parsed = new URL(cleaned);
  } catch {
    return null;
  }
  if (parsed.username || parsed.password) return null;
  const proto = parsed.protocol.toLowerCase();
  const rawHost = parsed.hostname.toLowerCase();
  if (!rawHost || rawHost.endsWith('.')) return null;
  const host = rawHost.replace(/^\[|\]$/g, '');
  const isLocalHost = host === 'localhost' || host === '127.0.0.1' || host === '::1';
  const runningLocal =
    typeof window === 'undefined' ||
    window.location.hostname === 'localhost' ||
    window.location.hostname === '127.0.0.1';

  if (proto === 'https:' || proto === 'wss:') {
    if (isBlockedPrivateIp(rawHost) && !isLocalHost) return null;
    if (isLocalHost && !runningLocal) return null;
    return parsed.toString().replace(/\/+$/, '');
  }
  if ((proto === 'http:' || proto === 'ws:') && isLocalHost && runningLocal) {
    return parsed.toString().replace(/\/+$/, '');
  }
  return null;
}

export function getClientId(): string {
  try {
    let id = localStorage.getItem(STORAGE_KEYS.clientId);
    if (!id) {
      id = 'web_' + Math.random().toString(36).slice(2, 10);
      localStorage.setItem(STORAGE_KEYS.clientId, id);
    }
    return id;
  } catch {
    return 'web_guest';
  }
}

function clearStaleBackendOverride(): void {
  try {
    localStorage.removeItem(STORAGE_KEYS.backendWsOverride);
    localStorage.removeItem(STORAGE_KEYS.legacyFlutterBackend);
  } catch {
    // Ignore storage errors in sandboxed iframes
  }
}

export class RequestTimeoutError extends Error {
  constructor(message = 'Request timed out waiting for server response') {
    super(message);
    this.name = 'RequestTimeoutError';
  }
}

export class HttpStatusError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'HttpStatusError';
    this.status = status;
  }
}

export function isAbortError(err: unknown): boolean {
  if (err instanceof RequestTimeoutError) return false;
  if (typeof DOMException !== 'undefined' && err instanceof DOMException && err.name === 'AbortError') {
    return true;
  }
  return err instanceof Error && err.name === 'AbortError';
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit = {},
  timeoutMs = 7500,
  externalSignal?: AbortSignal,
): Promise<Response> {
  const ctrl = new AbortController();
  let timedOut = false;
  const onAbort = () => ctrl.abort();
  if (externalSignal?.aborted) {
    ctrl.abort();
  } else if (externalSignal) {
    externalSignal.addEventListener('abort', onAbort, { once: true });
  }
  const timer = setTimeout(() => {
    timedOut = true;
    ctrl.abort();
  }, timeoutMs);
  try {
    return await fetch(url, { ...init, signal: ctrl.signal });
  } catch (err) {
    if (timedOut && !externalSignal?.aborted) {
      throw new RequestTimeoutError(`Request timed out after ${Math.round(timeoutMs / 1000)}s`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
    if (externalSignal) {
      externalSignal.removeEventListener('abort', onAbort);
    }
  }
}

export async function probeHealth(
  wsOrHttp: string,
  signal?: AbortSignal,
): Promise<{ ok: boolean; rttMs: number; platformVersion?: string }> {
  const httpBase = toHttpUrl(wsOrHttp);
  if (!httpBase || signal?.aborted) return { ok: false, rttMs: 0 };
  const t0 = performance.now();
  try {
    const resp = await fetchWithTimeout(`${httpBase}/health`, { cache: 'no-store' }, 4500, signal);
    if (!resp.ok) return { ok: false, rttMs: 0 };
    const body = (await resp.json()) as { status?: string; platform_version?: string };
    return {
      ok: body.status === 'ok',
      rttMs: Math.max(1, Math.round(performance.now() - t0)),
      platformVersion: body.platform_version,
    };
  } catch {
    return { ok: false, rttMs: 0 };
  }
}

function isTrustedQueryBackendHost(rawHost: string): boolean {
  const h = rawHost.toLowerCase().replace(/^\[|\]$/g, '').replace(/\.+$/, '');
  return (
    h === 'localhost' ||
    h === '127.0.0.1' ||
    h === '::1' ||
    h === 'vaanisetu-api.hukum-ki-tikki.workers.dev' ||
    h.endsWith('.trycloudflare.com') ||
    h.endsWith('.modal.run') ||
    h.endsWith('.a.run.app') ||
    h.endsWith('.quantummindnetwork.com')
  );
}

export async function discoverBackendFromKV(signal?: AbortSignal): Promise<ResolvedBackend | null> {
  if (typeof window === 'undefined' || signal?.aborted) return null;
  // 1. Check explicit ?backend= query override (strict SSRF & trusted-host validation)
  const queryOverride = (() => {
    try {
      const params = new URLSearchParams(window.location.search);
      const rawQuery = (params.get('backend') || '').trim();
      const validated = validateBackendUrl(rawQuery);
      if (!validated) return '';
      const host = new URL(validated.replace(/^wss:/i, 'https:').replace(/^ws:/i, 'http:')).hostname;
      return isTrustedQueryBackendHost(host) ? validated : '';
    } catch {
      return '';
    }
  })();
  if (queryOverride) {
    const res = await probeHealth(queryOverride, signal);
    if (signal?.aborted) return null;
    if (res.ok) {
      const wsUrl = toWsUrl(queryOverride);
      const httpUrl = toHttpUrl(queryOverride);
      try {
        localStorage.setItem(STORAGE_KEYS.backendWsOverride, wsUrl);
      } catch {
        // Ignore
      }
      return { wsUrl, httpUrl, rttMs: res.rttMs, source: 'query_param', platformVersion: res.platformVersion };
    }
  }

  // 2. Try Cloudflare KV runtime-config.json first whenever stored override is ephemeral or empty
  const cachedOverride = (() => {
    try {
      const rawCached = (
        localStorage.getItem(STORAGE_KEYS.backendWsOverride) ||
        localStorage.getItem(STORAGE_KEYS.legacyFlutterBackend) ||
        ''
      ).replace(/^"|"$/g, '');
      const valid = validateBackendUrl(rawCached) || '';
      if (rawCached && !valid) {
        clearStaleBackendOverride();
      }
      return valid;
    } catch {
      return '';
    }
  })();

  if (cachedOverride && !isEphemeralTunnel(cachedOverride)) {
    const res = await probeHealth(cachedOverride, signal);
    if (signal?.aborted) return null;
    if (res.ok) {
      return {
        wsUrl: toWsUrl(cachedOverride),
        httpUrl: toHttpUrl(cachedOverride),
        rttMs: res.rttMs,
        source: 'local_cache',
        platformVersion: res.platformVersion,
      };
    }
  }

  try {
    const kvResp = await fetchWithTimeout(
      `/runtime-config.json?ts=${Date.now()}`,
      { cache: 'no-store' },
      5000,
      signal,
    );
    if (signal?.aborted) return null;
    if (kvResp.ok) {
      const cfg = (await kvResp.json()) as RuntimeConfigJson;
      const kvUrl = validateBackendUrl(cfg.backend_ws_url || cfg.backendUrl || '') || '';
      if (kvUrl) {
        const health = await probeHealth(kvUrl, signal);
        if (signal?.aborted) return null;
        if (health.ok) {
          const wsUrl = toWsUrl(kvUrl);
          try {
            localStorage.setItem(STORAGE_KEYS.backendWsOverride, wsUrl);
          } catch {
            // Ignore
          }
          return {
            wsUrl,
            httpUrl: toHttpUrl(kvUrl),
            rttMs: health.rttMs,
            source: cfg.source || 'cloudflare_kv',
            platformVersion: health.platformVersion,
          };
        }
      }
    }
  } catch {
    // Fallback to preview mode
  }

  // 3. Fallback to fixed Workers gateway if KV quick tunnel failed or timed out
  if (!signal?.aborted) {
    const gwHealth = await probeHealth(FIXED_WORKER_GATEWAY_HTTP, signal);
    if (signal?.aborted) return null;
    if (gwHealth.ok) {
      return {
        wsUrl: FIXED_WORKER_GATEWAY_WS,
        httpUrl: FIXED_WORKER_GATEWAY_HTTP,
        rttMs: gwHealth.rttMs,
        source: 'cloudflare_worker_gateway',
        platformVersion: gwHealth.platformVersion,
      };
    }
  }

  // 4. Stale cached ephemeral tunnel check + auto-heal clear
  if (signal?.aborted) return null;
  if (cachedOverride) {
    const res = await probeHealth(cachedOverride, signal);
    if (signal?.aborted) return null;
    if (res.ok) {
      return {
        wsUrl: toWsUrl(cachedOverride),
        httpUrl: toHttpUrl(cachedOverride),
        rttMs: res.rttMs,
        source: 'cached_override',
        platformVersion: res.platformVersion,
      };
    }
    if (isEphemeralTunnel(cachedOverride)) {
      clearStaleBackendOverride();
    }
  }

  return null;
}

export class VaaniApiClient {
  private httpBase = '';
  private onBackendChange?: (resolved: ResolvedBackend | null) => void;

  constructor(httpBase = '', onBackendChange?: (resolved: ResolvedBackend | null) => void) {
    this.httpBase = httpBase;
    this.onBackendChange = onBackendChange;
  }

  setHttpBase(httpBase: string): void {
    this.httpBase = httpBase.replace(/\/+$/, '');
  }

  setOnBackendChange(onBackendChange?: (resolved: ResolvedBackend | null) => void): void {
    this.onBackendChange = onBackendChange;
  }

  getHttpBase(): string {
    return this.httpBase;
  }

  private async requestWithSelfHeal(path: string, init: RequestInit = {}, timeoutMs = 25000): Promise<Response> {
    if (!this.httpBase) {
      throw new Error('Preview mode active — connect Sovereign GPU node to run live inference.');
    }
    const headers: Record<string, string> = {
      'X-VaaniSetu-Client-Id': getClientId(),
      ...(init.headers as Record<string, string> | undefined),
    };
    const extSignal = init.signal ?? undefined;
    const attempt = async (base: string) => {
      const resp = await fetchWithTimeout(`${base}${path}`, { ...init, headers }, timeoutMs, extSignal);
      if (!resp.ok) {
        let msg = `Request returned HTTP ${resp.status}`;
        try {
          const errJson = (await resp.json()) as { detail?: string };
          if (errJson.detail) msg = errJson.detail;
        } catch {
          // Ignore non-JSON error body
        }
        throw new HttpStatusError(resp.status, msg);
      }
      return resp;
    };

    try {
      return await attempt(this.httpBase);
    } catch (err) {
      if (extSignal?.aborted || isAbortError(err)) {
        throw err instanceof Error ? err : new DOMException('Aborted', 'AbortError');
      }
      // Do not waste KV probes on deterministic 4xx client/validation/rate-limit errors
      if (
        err instanceof HttpStatusError &&
        err.status >= 400 &&
        err.status < 500 &&
        err.status !== 404
      ) {
        throw err;
      }
      const healed = await discoverBackendFromKV(extSignal);
      if (extSignal?.aborted) {
        throw new DOMException('Aborted', 'AbortError');
      }
      if (healed && healed.httpUrl !== this.httpBase) {
        this.httpBase = healed.httpUrl;
        this.onBackendChange?.(healed);
        return await attempt(this.httpBase);
      }
      throw err instanceof Error ? err : new Error('Live server temporarily unavailable');
    }
  }

  private async requestJson<T>(path: string, init: RequestInit = {}, timeoutMs = 25000): Promise<T> {
    const resp = await this.requestWithSelfHeal(path, init, timeoutMs);
    return (await resp.json()) as T;
  }

  private async requestBlob(path: string, init: RequestInit = {}, timeoutMs = 60000): Promise<Blob> {
    const resp = await this.requestWithSelfHeal(path, init, timeoutMs);
    return resp.blob();
  }

  async putSpeechPreferences(prefs: Partial<SpeechPreferences>): Promise<SpeechPreferences> {
    return this.requestJson<SpeechPreferences>('/api/v1/user/speech-preferences', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...prefs, prefs_schema_version: 2 }),
    });
  }

  async translateAudioNote(
    file: File,
    params: { targetLang: string; hometown?: string; tone?: string; domain?: string; asrMode?: string },
  ): Promise<{
    detected_src_lang: string;
    asr_text: string;
    translated_text: string;
    audio_wav_b64?: string;
    total_ms: number;
  }> {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('target_lang', params.targetLang);
    fd.append('hometown', params.hometown || '');
    fd.append('tone', params.tone || 'neutral');
    fd.append('domain', params.domain || 'general');
    fd.append('asr_mode', params.asrMode || 'translate');
    fd.append('response_format', 'json');
    return this.requestJson('/v1/s2s/translate-audio', { method: 'POST', body: fd }, 45000);
  }

  async processDocument(
    file: File | null | undefined,
    opts: {
      targetLang: string;
      domain: string;
      redactPii: boolean;
      translate: boolean;
      pillar: string;
      templateId?: string;
      extractedMarkdown?: string;
      forceAutoCrop?: boolean;
      signal?: AbortSignal;
    },
  ): Promise<Record<string, unknown>> {
    const fd = new FormData();
    if (file) {
      fd.append('file', file);
    }

    if (opts.pillar === 'translate') {
      if (!file && opts.extractedMarkdown) {
        fd.append('extracted_markdown', opts.extractedMarkdown);
      }
      fd.append('target_langs', JSON.stringify([opts.targetLang]));
      fd.append('domain', opts.domain);
      fd.append('redact_pii', String(opts.redactPii));
      return this.requestJson('/v1/documents/translate-batch', { method: 'POST', body: fd, signal: opts.signal }, 95000);
    }

    if (!file) {
      throw new Error('Document file is required for this operation.');
    }

    if (opts.pillar === 'extract') {
      fd.append('target_lang', opts.targetLang);
      fd.append('domain', opts.domain);
      fd.append('redact_pii', String(opts.redactPii));
      fd.append('force_auto_crop', String(opts.forceAutoCrop ?? true));
      if (opts.templateId) {
        fd.append('template_id', opts.templateId);
      }
      return this.requestJson('/v1/documents/extract', { method: 'POST', body: fd, signal: opts.signal }, 95000);
    }
    if (opts.pillar === 'classify') {
      fd.append('redact_pii', String(opts.redactPii));
      return this.requestJson('/v1/documents/classify', { method: 'POST', body: fd, signal: opts.signal }, 60000);
    }
    if (opts.pillar === 'split') {
      fd.append('redact_pii', String(opts.redactPii));
      return this.requestJson('/v1/documents/split', { method: 'POST', body: fd, signal: opts.signal }, 95000);
    }
    fd.append('target_lang', opts.targetLang);
    fd.append('domain', opts.domain);
    fd.append('redact_pii', String(opts.redactPii));
    fd.append('translate', String(opts.translate));
    fd.append('force_auto_crop', String(opts.forceAutoCrop ?? true));
    return this.requestJson('/v1/documents/process', { method: 'POST', body: fd, signal: opts.signal }, 95000);
  }

  async processDocumentStream(
    file: File,
    opts: {
      targetLang: string;
      domain: string;
      redactPii: boolean;
      translate: boolean;
      forceAutoCrop?: boolean;
      signal?: AbortSignal;
      onStage?: (stageEv: {
        stage?: string;
        percent?: number;
        message?: string;
        elapsed_ms?: number;
      }) => void;
    },
    onPage?: (pageEv: {
      page: number;
      total_pages: number;
      ocr_engine?: string;
      text?: string;
      preview?: { mime?: string; data_b64?: string } | null;
      boxes?: Array<Record<string, unknown>>;
      image_quality?: Record<string, unknown>;
      elapsed_ms?: number;
    }) => void,
  ): Promise<Record<string, unknown>> {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('target_lang', opts.targetLang);
    fd.append('domain', opts.domain);
    fd.append('redact_pii', String(opts.redactPii));
    fd.append('translate', String(opts.translate));
    fd.append('force_auto_crop', String(opts.forceAutoCrop ?? true));

    try {
      const resp = await this.requestWithSelfHeal(
        '/v1/documents/process-stream',
        { method: 'POST', body: fd, signal: opts.signal },
        180000,
      );
      const ctype = (resp.headers.get('content-type') || '').toLowerCase();
      if (!ctype.includes('text/event-stream') || !resp.body || typeof resp.body.getReader !== 'function') {
        return (await resp.json()) as Record<string, unknown>;
      }
      let finalResult: Record<string, unknown> | null = null;
      let streamErrorMsg: string | null = null;

      await consumeSseStreamCleanly(
        resp,
        (evt) => {
          let dataObj: Record<string, unknown>;
          try {
            dataObj = JSON.parse(evt.data) as Record<string, unknown>;
          } catch {
            return;
          }
          if (evt.event === 'stage') {
            opts.onStage?.(
              dataObj as {
                stage?: string;
                percent?: number;
                message?: string;
                elapsed_ms?: number;
              },
            );
          } else if (evt.event === 'page') {
            onPage?.(dataObj as Parameters<NonNullable<typeof onPage>>[0]);
          } else if (evt.event === 'error') {
            streamErrorMsg = String(dataObj.detail || 'Streaming document error');
          } else if (evt.event === 'complete' || evt.event === 'completed') {
            finalResult = dataObj;
          }
        },
        { signal: opts.signal, drainGraceMs: 1500 },
      );

      if (streamErrorMsg) throw new Error(streamErrorMsg);
      if (finalResult) return finalResult;
      if (opts.signal?.aborted) {
        throw new DOMException('Aborted', 'AbortError');
      }
      return await this.processDocument(file, { ...opts, pillar: 'parse', translate: opts.translate, signal: opts.signal });
    } catch (err) {
      if (opts.signal?.aborted || isAbortError(err)) {
        throw err instanceof Error ? err : new DOMException('Aborted', 'AbortError');
      }
      const msg = err instanceof Error ? err.message : '';
      if (msg.includes('HTTP 404') || msg.includes('HTTP 405')) {
        return this.processDocument(file, { ...opts, pillar: 'parse', translate: opts.translate, signal: opts.signal });
      }
      throw err;
    }
  }

  async exportDocument(
    payload: {
      export_format: string;
      filename: string;
      target_lang: string;
      target_language_name: string;
      doc_category?: string;
      markdown: string;
      csv?: string;
      fields?: Record<string, string>;
    },
    signal?: AbortSignal,
  ): Promise<Blob> {
    return this.requestBlob(
      '/v1/documents/export',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal,
      },
      45000,
    );
  }

  async searchOpdCatalog(q: string, form: string, signal: AbortSignal): Promise<MedicineCandidate[]> {
    return this.requestJson('/v1/documents/opd-prescription/catalog', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ query: q, form }), signal,
    }, 8000);
  }

  async scanOpdPrescription(photo: Blob, signal: AbortSignal, deepRead = false): Promise<OpdResult> {
    return this.requestJson('/v1/documents/opd-prescription' + (deepRead ? '?deep_read=true' : ''), {
      method: 'POST',
      headers: { 'Content-Type': photo.type || 'application/octet-stream' },
      body: photo,
      signal,
    }, 60000);
  }

  async reviewOpdLines(lines: string[], signal: AbortSignal): Promise<OpdReview> {
    return this.requestJson('/v1/documents/opd-prescription/review', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lines }),
      signal,
    }, 10000);
  }

  async listDocumentCategories(
    signal?: AbortSignal,
  ): Promise<{
    categories: Array<{
      slug: string;
      label: string;
      schema_fields?: string[];
      is_builtin: boolean;
      usage_count: number;
    }>;
  }> {
    return this.requestJson('/v1/documents/categories', { signal }, 15000);
  }

  async qaDocument(
    payload: {
      extracted_markdown: string;
      translated_markdown: string;
      question: string;
      target_lang: string;
      speak_answer: boolean;
    },
    signal?: AbortSignal,
  ): Promise<{ answer: string; confidence?: number; audio_wav_b64?: string }> {
    return this.requestJson('/v1/documents/qa', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
  }

  async speakDocument(
    payload: { text: string; target_lang: string; speaker?: string },
    signal?: AbortSignal,
  ): Promise<Blob> {
    return this.requestBlob(
      '/v1/documents/speak',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal,
      },
      60000,
    );
  }

  async reconcileDocumentBatch(pages: Array<Record<string, unknown>>): Promise<{
    status: string;
    verify_gate: string;
    total_pages: number;
    total_expected: number;
    total_extracted: number;
    completeness_pct: number;
    missing_serials: Array<{ serial_no: number; page: number; severity: string; reason: string }>;
    duplicate_ids: Array<{ id_no: string; first_page: number; duplicate_page: number }>;
    records: Array<Record<string, unknown>>;
    csv: string;
    bytes_stored_on_disk: number;
  }> {
    return this.requestJson('/v1/documents/reconcile-batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pages }),
    });
  }

  async listAgents(): Promise<{ count: number; agents: Array<Record<string, unknown>> }> {
    return this.requestJson('/api/v1/agents');
  }

  async autoBuildAgent(payload: {
    description: string;
    language: string;
    domain: string;
    voice_persona: string;
  }): Promise<{ agent: Record<string, unknown> }> {
    return this.requestJson('/api/v1/agents/auto-build', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  }

  async deleteAgent(agentId: string): Promise<{ deleted: boolean; agent_id: string }> {
    return this.requestJson(`/api/v1/agents/${encodeURIComponent(agentId)}`, {
      method: 'DELETE',
    });
  }

  async getAgentInsights(agentId: string): Promise<Record<string, unknown>> {
    return this.requestJson(`/api/v1/agents/${encodeURIComponent(agentId)}/insights`);
  }

  async runAbVerify(agentId: string, variantBPrompt?: string): Promise<Record<string, unknown>> {
    return this.requestJson(`/api/v1/agents/${encodeURIComponent(agentId)}/ab-verify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(variantBPrompt ? { variant_b_prompt: variantBPrompt } : {}),
    });
  }

  async createCampaign(payload: {
    name: string;
    agent_id: string;
    provider: string;
    csv_content: string;
    compliance_mode?: 'trai_standard' | 'rbi_recovery_2027';
    grievance_contact?: string;
    recovery_metadata_retention_days?: number;
  }): Promise<{ campaign: Record<string, unknown> }> {
    return this.requestJson('/api/v1/campaigns', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  }

  async startCampaign(campaignId: string): Promise<{ campaign: Record<string, unknown> }> {
    return this.requestJson(`/api/v1/campaigns/${encodeURIComponent(campaignId)}/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
  }

  async registerVoiceCloneProfile(payload: {
    file: File;
    profileName: string;
    targetLang: string;
    dpdpConsentConfirmed: boolean;
  }): Promise<Record<string, unknown>> {
    const fd = new FormData();
    fd.append('file', payload.file);
    fd.append('profile_name', payload.profileName);
    fd.append('target_lang', payload.targetLang);
    fd.append('dpdp_consent_confirmed', String(payload.dpdpConsentConfirmed));
    return this.requestJson('/api/v1/studio/voice-clone-profile', { method: 'POST', body: fd }, 30000);
  }

  async getStudioVoices(): Promise<{
    personas?: Array<{ id: string; label: string; name?: string; style?: string; gender?: string }>;
    tones?: string[];
  }> {
    const raw = await this.requestJson<{
      personas?: Array<{ id: string; label?: string; name?: string; style?: string; gender?: string }>;
      tones?: string[];
    }>('/api/v1/studio/voices');
    const personas = Array.isArray(raw.personas)
      ? raw.personas
          .filter((p) => p && typeof p.id === 'string' && p.id.trim().length > 0)
          .map((p) => {
            const label =
              p.label?.trim() ||
              (p.name?.trim()
                ? p.style?.trim()
                  ? `${p.name.trim()} · ${p.style.trim()}`
                  : p.name.trim()
                : p.id.trim());
            return { ...p, id: p.id.trim(), label };
          })
      : undefined;
    return { ...raw, personas };
  }

  async getTelephonyProviders(): Promise<{
    providers?: Array<{ id: string; label: string; mode?: string }>;
  }> {
    const raw = await this.requestJson<{
      providers?: Array<{
        id?: string;
        provider_id?: string;
        label?: string;
        display_name?: string;
        mode?: string;
      }>;
    }>('/api/v1/telephony/providers');
    const providers = Array.isArray(raw.providers)
      ? raw.providers
          .map((p) => {
            const id = (p.id || p.provider_id || '').trim();
            const label = (p.label || p.display_name || id).trim();
            return { id, label, mode: p.mode };
          })
          .filter((p) => p.id.length > 0 && p.label.length > 0)
      : undefined;
    return { providers };
  }

  async getDemoRingStatus(): Promise<{
    pin_configured: boolean;
    allowlist_configured: boolean;
    allowlist_count: number;
    plivo_configured: boolean;
    exotel_configured: boolean;
    carrier_recording_ready: boolean;
    human_transfer_ready?: boolean;
    plivo_from_masked: string;
    live_did_masked?: string;
    ready: boolean;
  }> {
    return this.requestJson('/api/v1/telephony/demo-ring/status');
  }

  async triggerLiveCall(payload: {
    phone: string;
    pin: string;
    provider: 'plivo' | 'exotel';
    agent_id?: string;
    self_requested_consent?: boolean;
  }): Promise<{
    status: string;
    provider: string;
    call_id: string;
    recipient_masked: string;
    masked_to?: string;
    transcript_token?: string;
    agent_id: string;
    compliance_mode: string;
    consent_logged?: boolean;
    bytes_stored_on_disk: number;
  }> {
    return this.requestJson('/api/v1/telephony/live-call', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Demo-Pin': payload.pin,
      },
      body: JSON.stringify({
        phone: payload.phone,
        provider: payload.provider,
        ...(payload.agent_id ? { agent_id: payload.agent_id } : {}),
        ...(typeof payload.self_requested_consent === 'boolean'
          ? { self_requested_consent: payload.self_requested_consent }
          : {}),
      }),
    });
  }

  async listRecentCarrierCalls(pin: string): Promise<{
    count: number;
    calls: Array<{
      call_id: string;
      provider: string;
      direction: string;
      masked_phone: string;
      agent_id: string;
      status: string;
      transcript_token: string;
    }>;
  }> {
    return this.requestJson('/api/v1/telephony/calls/recent', {
      headers: { 'X-Demo-Pin': pin },
    });
  }

  getCallEventsStreamUrl(callId: string, token: string): string {
    return `${this.httpBase}/api/v1/telephony/calls/${encodeURIComponent(callId)}/events?token=${encodeURIComponent(token)}`;
  }

  async pollCallEventsOnce(
    callId: string,
    token: string,
  ): Promise<Array<Record<string, unknown>>> {
    const url = `${this.getCallEventsStreamUrl(callId, token)}&once=true`;
    const res = await fetch(url, {
      method: 'GET',
      cache: 'no-store',
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const text = await res.text();
    const out: Array<Record<string, unknown>> = [];
    for (const rawLine of text.split(/\r?\n/)) {
      const line = rawLine.trim();
      if (!line.startsWith('data:')) continue;
      const body = line.slice(5).trim();
      if (!body) continue;
      try {
        out.push(JSON.parse(body) as Record<string, unknown>);
      } catch {
        // Ignore malformed SSE line cleanly
      }
    }
    return out;
  }

  async getCallSummary(
    callId: string,
    token: string,
  ): Promise<{ available: boolean; call_id?: string; summary?: Record<string, unknown> }> {
    return this.requestJson(
      `/api/v1/telephony/calls/${encodeURIComponent(callId)}/summary?token=${encodeURIComponent(token)}`,
    );
  }

  async triggerDemoRing(payload: {
    phone: string;
    pin: string;
    provider: 'plivo' | 'exotel';
    agent_id?: string;
    self_requested_consent?: boolean;
  }): Promise<{
    status: string;
    provider: string;
    call_id: string;
    recipient_masked: string;
    masked_to?: string;
    transcript_token?: string;
    agent_id: string;
    compliance_mode: string;
    consent_logged?: boolean;
    bytes_stored_on_disk: number;
  }> {
    return this.triggerLiveCall(payload);
  }

  async synthesizeStudioPreview(payload: {
    text: string;
    target_lang: string;
    voice_persona: string;
    pace: number;
    pitch: number;
  }): Promise<{ audio_wav_b64: string; tts_ms: number; sample_rate_hz: number }> {
    return this.requestJson('/api/v1/studio/tts-preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, response_format: 'json' }),
    });
  }

  async dubStudioLine(payload: {
    block_id: string;
    text: string;
    src_lang: string;
    target_lang: string;
    voice_persona: string;
    pace: number;
    pitch: number;
    tone: string;
  }): Promise<{ translated_text: string; audio_wav_b64?: string; total_ms: number }> {
    return this.requestJson('/api/v1/studio/dub-line', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  }

  async translateStudioText(
    payload: {
      text: string;
      src_lang: string;
      target_lang: string;
      mode: string;
      domain: string;
      tone: string;
    },
    signal?: AbortSignal,
  ): Promise<{ output_text: string; latin_transliteration: string; mt_ms: number }> {
    return this.requestJson('/api/v1/studio/translate-text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
  }

  async getModelRegistry(): Promise<{
    brand: string;
    sovereign_own_models: boolean;
    third_party_ai_proxies: number;
    profile: string;
    license_mode: string;
    models: Array<Record<string, unknown>>;
    vram: Record<string, unknown>;
  }> {
    return this.requestJson('/api/v1/models/registry');
  }

  async createBridgeRoom(payload: {
    host_name: string;
    host_lang: string;
    hometown?: string;
    title?: string;
  }): Promise<{
    room_code: string;
    title: string;
    seat_count: number;
    max_seats: number;
    ttl_sec: number;
    invite_path: string;
    zero_disk_audio: boolean;
  }> {
    return this.requestJson('/api/v1/rooms', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  }

  async getBridgeRoom(roomCode: string): Promise<{
    room_code: string;
    title: string;
    seat_count: number;
    max_seats: number;
    ttl_remaining_sec: number;
    participants: Array<{ id: string; name: string; lang: string; lang_name: string; native_name: string }>;
  }> {
    return this.requestJson(`/api/v1/rooms/${encodeURIComponent(roomCode.trim().toUpperCase())}`);
  }

  async getSmartFrameCapabilities(): Promise<Record<string, unknown>> {
    return this.requestJson('/api/v1/smart-frame/capabilities');
  }

  async analyzeSmartFrame(
    file: File | Blob,
    opts: {
      targetLang: string;
      hometown?: string;
      scenario?: string;
      redactPii?: boolean;
      translateEnabled?: boolean;
      forceAutoCrop?: boolean;
      speakCue?: boolean;
      signal?: AbortSignal;
    },
  ): Promise<SmartFrameAnalysisResponse> {
    const fd = new FormData();
    fd.append('file', file, file instanceof File ? file.name : 'hud_frame.jpg');
    fd.append('target_lang', opts.targetLang);
    if (opts.hometown) fd.append('hometown', opts.hometown);
    fd.append('scenario', opts.scenario ?? 'auto');
    fd.append('redact_pii', opts.redactPii ? 'true' : 'false');
    fd.append('translate_enabled', opts.translateEnabled === false ? 'false' : 'true');
    fd.append('force_auto_crop', opts.forceAutoCrop === false ? 'false' : 'true');
    fd.append('speak_cue', opts.speakCue === true ? 'true' : 'false');
    return this.requestJson('/api/v1/smart-frame/analyze-frame', { method: 'POST', body: fd, signal: opts.signal }, 60000);
  }

  async analyzeSmartFrameStream(
    file: File | Blob,
    opts: {
      targetLang: string;
      hometown?: string;
      scenario?: string;
      redactPii?: boolean;
      translateEnabled?: boolean;
      forceAutoCrop?: boolean;
      speakCue?: boolean;
      signal?: AbortSignal;
      onStage?: (ev: {
        stage?: string;
        percent?: number;
        message?: string;
        elapsed_ms?: number;
        duration_ms?: number;
      }) => void;
    },
  ): Promise<SmartFrameAnalysisResponse> {
    const fd = new FormData();
    fd.append('file', file, file instanceof File ? file.name : 'hud_frame.jpg');
    fd.append('target_lang', opts.targetLang);
    if (opts.hometown) fd.append('hometown', opts.hometown);
    fd.append('scenario', opts.scenario ?? 'auto');
    fd.append('redact_pii', opts.redactPii ? 'true' : 'false');
    fd.append('translate_enabled', opts.translateEnabled === false ? 'false' : 'true');
    fd.append('force_auto_crop', opts.forceAutoCrop === false ? 'false' : 'true');
    fd.append('speak_cue', opts.speakCue === true ? 'true' : 'false');

    try {
      const resp = await this.requestWithSelfHeal(
        '/api/v1/smart-frame/analyze-frame-stream',
        { method: 'POST', body: fd, signal: opts.signal },
        120000,
      );
      const ctype = (resp.headers.get('content-type') || '').toLowerCase();
      if (!ctype.includes('text/event-stream') || !resp.body || typeof resp.body.getReader !== 'function') {
        return (await resp.json()) as SmartFrameAnalysisResponse;
      }
      let finalRes: SmartFrameAnalysisResponse | null = null;
      let streamErrorMsg: string | null = null;

      await consumeSseStreamCleanly(
        resp,
        (evt) => {
          let dataObj: Record<string, unknown>;
          try {
            dataObj = JSON.parse(evt.data) as Record<string, unknown>;
          } catch {
            return;
          }
          if (evt.event === 'stage') {
            opts.onStage?.(dataObj as Parameters<NonNullable<typeof opts.onStage>>[0]);
          } else if (evt.event === 'error') {
            streamErrorMsg = String(dataObj.detail || 'Q-Vision streaming error');
          } else if (evt.event === 'complete' || evt.event === 'completed' || dataObj.stage === 'completed') {
            finalRes = (dataObj.result ?? dataObj) as unknown as SmartFrameAnalysisResponse;
          }
        },
        { signal: opts.signal, drainGraceMs: 1500 },
      );

      if (streamErrorMsg) throw new Error(streamErrorMsg);
      if (finalRes) return finalRes;
      if (opts.signal?.aborted) {
        throw new DOMException('Aborted', 'AbortError');
      }
      return await this.analyzeSmartFrame(file, opts);
    } catch (err) {
      if (opts.signal?.aborted || isAbortError(err)) {
        throw err instanceof Error ? err : new DOMException('Aborted', 'AbortError');
      }
      const msg = err instanceof Error ? err.message : '';
      if (msg.includes('HTTP 404') || msg.includes('HTTP 405')) {
        return this.analyzeSmartFrame(file, opts);
      }
      throw err;
    }
  }

  async askSmartFrameMesh(payload: {
    question: string;
    target_lang: string;
    scenario: string;
    scene_summary: string;
    detected_texts: string[];
    objects: string[];
    speak_answer: boolean;
  }): Promise<SmartFrameMeshResponse> {
    return this.requestJson('/api/v1/smart-frame/agent-mesh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  }

  async classifyShortReply(
    text: string,
    language = 'hi',
  ): Promise<{
    matched: boolean;
    intent: string;
    canonical_action: string;
    confidence: number;
    trai_dnd_action: string;
    normalization_ms: number;
  }> {
    return this.requestJson('/api/v1/voice/short-reply', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, language }),
    });
  }

  async listMonitoringIssues(): Promise<{
    count: number;
    open_count: number;
    issues: Array<{
      issue_id: string;
      agent_id: string;
      agent_name: string;
      severity: string;
      status: string;
      csat_impact: string;
      failed_calls_24h: number;
      root_cause: string;
      suggested_fix: string;
      proposed_prompt_patch: string;
      applied_version: number;
    }>;
  }> {
    return this.requestJson('/api/v1/monitoring/issues');
  }

  async approveMonitoringFix(
    issueId: string,
    customPromptPatch?: string,
  ): Promise<{
    status: string;
    issue: {
      issue_id: string;
      agent_id: string;
      agent_name: string;
      severity: string;
      status: string;
      csat_impact: string;
      failed_calls_24h: number;
      root_cause: string;
      suggested_fix: string;
      proposed_prompt_patch: string;
      applied_version: number;
    };
  }> {
    return this.requestJson(`/api/v1/monitoring/issues/${encodeURIComponent(issueId)}/approve-fix`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(customPromptPatch ? { custom_prompt_patch: customPromptPatch } : {}),
    });
  }

  async getCallAnalytics(): Promise<{
    bytes_stored_on_disk: number;
    summary: Record<string, number>;
    dispositions: Array<{ label: string; share_pct: number }>;
    daily_volume: Array<{ day: string; calls: number; resolved_pct?: number }>;
    retry_workflows: Array<{ workflow_id: string; name: string; rule: string; active: boolean }>;
  }> {
    return this.requestJson('/api/v1/analytics/calls');
  }

  async getVertical(slug: string): Promise<{ vertical: Record<string, unknown> }> {
    return this.requestJson(`/api/v1/verticals/${encodeURIComponent(slug)}`);
  }

  async applyPartner(payload: {
    company_name: string;
    contact_name: string;
    work_email: string;
    monthly_minutes: number;
    deployment_mode: string;
    primary_vertical: string;
    notes: string;
  }): Promise<{
    status: string;
    lead: {
      lead_id: string;
      partner_tier: string;
      estimated_partner_margin_pct: number;
      wholesale_paise_per_min: number;
    };
  }> {
    return this.requestJson('/api/v1/partners/apply', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  }
}
