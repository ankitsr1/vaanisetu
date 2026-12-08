import fs from "node:fs/promises";
import path from "node:path";

export const PACKAGE_NAME = "vaanisetu-mcp";
export const PACKAGE_VERSION = "2.2.0";
export const PROTOCOL_VERSION = "2024-11-05";

const MAX_AUDIO_BYTES = 10 * 1024 * 1024;
const MAX_DOC_BYTES = 15 * 1024 * 1024;
const REQUEST_TIMEOUT_MS = 45000;

export const VAANISETU_TOOLS = [
  {
    name: "vaanisetu_resolve_hometown",
    description:
      "Resolve any Indian city, town, district, or language name (e.g., Varanasi, Coimbatore, Guwahati) into canonical language code, FLORES-200 script tag, and recommended neural voice speaker.",
    inputSchema: {
      type: "object",
      properties: {
        query: {
          type: "string",
          description: "City, town, district, or language query (e.g. 'Madurai', 'hi', 'Assamese').",
        },
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 20,
          default: 5,
          description: "Maximum candidate matches to return.",
        },
      },
      required: ["query"],
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_translate_audio",
    description:
      "Translate a voice note or spoken audio clip (.wav, .ogg/.opus, .mp3, .m4a, .webm, .flac) into a target Indian language strictly in RAM (0 bytes persisted on server disk). Returns ASR transcript, translated text, latency breakdown, and base64 24 kHz WAV output.",
    inputSchema: {
      type: "object",
      properties: {
        audio_b64: {
          type: "string",
          description: "Base64-encoded audio file bytes (max 10 MiB, <= 120s).",
        },
        audio_path: {
          type: "string",
          description: "Optional local audio file path when audio_b64 is not supplied.",
        },
        filename: {
          type: "string",
          default: "voice_note.wav",
          description: "Original filename hint with extension.",
        },
        target_lang: {
          type: "string",
          default: "hi",
          description: "Target 2-3 letter language code (e.g. 'hi', 'ta', 'bn', 'te', 'mr').",
        },
        hometown: {
          type: "string",
          default: "",
          description: "Optional hometown override resolved server-side (e.g. 'Madurai').",
        },
        src_lang: {
          type: "string",
          default: "auto",
          description: "Source language code or 'auto' for automatic Whisper/Conformer LID.",
        },
        tone: {
          type: "string",
          default: "natural",
          description: "Output register: 'natural'/'neutral', 'polite', or 'casual'.",
        },
        domain: {
          type: "string",
          default: "general",
          description: "Conversation domain hint ('general', 'healthcare', 'legal', 'commerce').",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_process_document",
    description:
      "Extract layout-aware Markdown, Page-First relevance index, tables, DPDP PII-masked spans, normalized [x0, y0, x1, y1] bounding boxes, and Indic translations from a PDF, DOCX, CSV, image, or text file strictly in RAM.",
    inputSchema: {
      type: "object",
      properties: {
        file_b64: {
          type: "string",
          description: "Base64-encoded document bytes (max 15 MiB).",
        },
        file_path: {
          type: "string",
          description: "Optional local document path when file_b64 is not supplied.",
        },
        filename: {
          type: "string",
          default: "document.txt",
          description: "Document filename with extension (.pdf, .png, .jpg, .docx, .csv, .txt).",
        },
        target_lang: {
          type: "string",
          default: "hi",
          description: "Target Indian language code (e.g. 'hi', 'ta', 'bn').",
        },
        hometown: {
          type: "string",
          default: "",
          description: "Optional hometown name used to pick target script.",
        },
        pii_mask: {
          type: "boolean",
          default: true,
          description: "Enable Indian DPDP PII masking (Aadhaar, PAN, UPI, Email, Phone).",
        },
        translate: {
          type: "boolean",
          default: true,
          description: "Translate extracted document content into target_lang.",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_ask_document",
    description:
      "Ask a natural-language question grounded strictly on an extracted document's text or Markdown, receiving a concise grounded answer in the chosen Indian language.",
    inputSchema: {
      type: "object",
      properties: {
        document_text: {
          type: "string",
          description: "Extracted or translated document content.",
        },
        question: {
          type: "string",
          description: "Question to answer from the document.",
        },
        target_lang: {
          type: "string",
          default: "hi",
          description: "Language code for the answer.",
        },
      },
      required: ["document_text", "question"],
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_pack_catalog",
    description:
      "List VaaniSetu offline INT8/ONNX model packs with download sizes, SHA-256 checksum contracts, and offline edge coverage.",
    inputSchema: {
      type: "object",
      properties: {
        language_filter: {
          type: "string",
          default: "",
          description: "Optional 2-3 letter language code to filter offline packs.",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_classify_document",
    description:
      "Classify an uploaded document strictly in RAM into custom or built-in document categories with confidence score, reasoning, and matched signals.",
    inputSchema: {
      type: "object",
      properties: {
        file_b64: {
          type: "string",
          description: "Base64-encoded document bytes (max 15 MiB).",
        },
        file_path: {
          type: "string",
          description: "Optional local document path when file_b64 is not supplied.",
        },
        filename: {
          type: "string",
          default: "document.txt",
          description: "Document filename with extension (.pdf, .png, .jpg, .docx, .txt).",
        },
        categories: {
          type: "array",
          description: "Optional array of candidate {type, description} objects.",
          items: {
            type: "object",
            properties: {
              type: { type: "string" },
              description: { type: "string" },
            },
            required: ["type"],
          },
        },
        pii_mask: {
          type: "boolean",
          default: true,
          description: "Mask Indian PII before scoring and returning reasoning.",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_split_document",
    description:
      "Split a multi-page PDF or verified ZIP document bundle strictly in RAM into contiguous typed page segments (invoice, ID card, Rx, circular) with page ranges.",
    inputSchema: {
      type: "object",
      properties: {
        file_b64: {
          type: "string",
          description: "Base64-encoded PDF or ZIP bundle bytes (max 15 MiB).",
        },
        file_path: {
          type: "string",
          description: "Optional local PDF/ZIP path when file_b64 is not supplied.",
        },
        filename: {
          type: "string",
          default: "bundle.pdf",
          description: "Bundle filename ending in .pdf or .zip.",
        },
        categories: {
          type: "array",
          description: "Optional array of candidate {type, description} objects for splitting.",
          items: {
            type: "object",
            properties: {
              type: { type: "string" },
              description: { type: "string" },
            },
            required: ["type"],
          },
        },
        pii_mask: {
          type: "boolean",
          default: true,
          description: "Mask Indian PII on every split page segment.",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_list_agents",
    description:
      "List all own-model VaaniSetu Voice Agents, their graph node counts, default language/hometown, and TRAI publish status.",
    inputSchema: {
      type: "object",
      properties: {},
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_auto_build_agent",
    description:
      "Generate and save a validated multi-node Voice Agent state-machine and TRAI guardrails from a plain-English or Indic description.",
    inputSchema: {
      type: "object",
      properties: {
        description: {
          type: "string",
          description: "Goal of the voice agent (e.g. 'Hospital OPD desk in Lucknow Hindi').",
        },
        language: {
          type: "string",
          default: "hi",
          description: "Target Indian language code ('hi', 'ta', 'te', 'bn', etc.).",
        },
        domain: {
          type: "string",
          default: "general",
          description: "Domain hint ('general', 'medical', 'banking', 'travel').",
        },
        voice_persona: {
          type: "string",
          default: "charvi",
          description: "Neural voice persona ('charvi', 'satvik', 'arjun', 'meera', 'dev').",
        },
      },
      required: ["description"],
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_speech_preferences",
    description:
      "Read or persist canonical VaaniSetu user speech preferences (output language, ASR mode, voice persona, pitch, pace, 3D visuals).",
    inputSchema: {
      type: "object",
      properties: {
        action: {
          type: "string",
          enum: ["get", "update"],
          default: "get",
          description: "Either 'get' current preferences or 'update' persisted fields.",
        },
        client_id: {
          type: "string",
          default: "default",
          description: "Cross-platform profile identifier.",
        },
        default_output_language: {
          type: "string",
          description: "Preferred output language code (e.g. 'hi', 'ta').",
        },
        asr_mode: {
          type: "string",
          description: "One of 'transcribe', 'translate', 'verbatim', 'translit', 'codemix'.",
        },
        voice_persona: {
          type: "string",
          description: "Voice persona ('charvi', 'satvik', 'arjun', 'meera', 'dev').",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "vaanisetu_analyze_ar_frame",
    description:
      "Analyze a Smart AI Frame camera snapshot (.png, .jpg, .webp) strictly in RAM (0 B stored on disk): extracts salient objects, Vaani-Vision™ Pro signage bounding boxes, DPDP PII-masked spans, 22-language translations, spatial decision cues, and AR_COG_SYNC_LOG telemetry.",
    inputSchema: {
      type: "object",
      properties: {
        image_b64: {
          type: "string",
          description: "Base64-encoded image frame bytes (max 5 MiB).",
        },
        image_path: {
          type: "string",
          description: "Optional local image path when image_b64 is not supplied.",
        },
        filename: {
          type: "string",
          default: "frame.jpg",
          description: "Frame filename with extension (.jpg, .png, .webp).",
        },
        target_lang: {
          type: "string",
          default: "hi",
          description: "Target Indian language code (e.g. 'hi', 'ta', 'gu', 'te').",
        },
        hometown: {
          type: "string",
          default: "",
          description: "Optional hometown override resolved server-side (e.g. 'Ahmedabad').",
        },
        scenario: {
          type: "string",
          default: "auto",
          description:
            "AR scenario preset ('auto', 'industrial', 'medical_opd', 'railway_signage', 'retail_accessibility', 'logistics_warehouse', 'conference_captions').",
        },
        redact_pii: {
          type: "boolean",
          default: true,
          description: "Apply Indian DPDP PII redaction before signage translation.",
        },
        speak_cue: {
          type: "boolean",
          default: false,
          description: "Also synthesize a 24 kHz WAV spatial cue response.",
        },
      },
      additionalProperties: false,
    },
  },
];

export const DEFAULT_LOCAL_API_URL = "http://127.0.0.1:8000";
export const DEFAULT_PUBLIC_API_ORIGIN = "https://vaanisetu-api.hukum-ki-tikki.workers.dev";

export function resolveApiUrl(env = process.env) {
  const raw = (
    env.VAANISETU_API_URL ||
    env.VAANISETU_DEFAULT_API_ORIGIN ||
    DEFAULT_LOCAL_API_URL
  ).trim();
  const cleaned = raw.replace(/\/+$/, "");
  let parsed;
  try {
    parsed = new URL(cleaned);
  } catch {
    throw new Error(`Invalid VAANISETU_API_URL: ${cleaned}`);
  }
  const proto = parsed.protocol.toLowerCase();
  if (proto !== "http:" && proto !== "https:") {
    throw new Error(`Unsupported VAANISETU_API_URL scheme: ${proto}`);
  }
  if (parsed.username || parsed.password) {
    throw new Error("VAANISETU_API_URL must not embed URL credentials.");
  }
  const host = parsed.hostname.toLowerCase().replace(/^\[|\]$/g, "");
  const isLoopback = host === "127.0.0.1" || host === "localhost" || host === "::1";
  if (proto === "http:" && !isLoopback) {
    throw new Error(
      `Refusing insecure plaintext http:// backend URL (${host}); require https:// for remote servers.`
    );
  }
  return cleaned;
}

const VALID_CLIENT_ID_RE = /^[A-Za-z0-9._:-]{1,64}$/;

function sanitizeClientId(rawId, fallback = "default") {
  const raw = rawId === undefined || rawId === null ? fallback : String(rawId);
  const cleaned = raw.trim();
  if (!cleaned) return fallback;
  if (!VALID_CLIENT_ID_RE.test(cleaned)) {
    return null;
  }
  return cleaned;
}

function sanitizeMultipartFilename(rawName) {
  const base = path.basename(String(rawName || "upload.bin"));
  const safe = base.replace(/[^A-Za-z0-9._-]/g, "_").replace(/^\.+/, "");
  return (safe || "upload.bin").slice(0, 120);
}

function buildHeaders(env = process.env, extra = {}) {
  const headers = {};
  for (const [k, v] of Object.entries(extra)) {
    if (typeof k === "string" && typeof v === "string" && !/[\r\n]/.test(k) && !/[\r\n]/.test(v)) {
      headers[k] = v;
    }
  }
  const key = (env.VAANISETU_API_KEY || "").trim();
  if (key && !/[\r\n]/.test(key)) {
    headers["X-API-Key"] = key;
  }
  const envClientId = (env.VAANISETU_CLIENT_ID || "").trim();
  if (envClientId && !("X-VaaniSetu-Client-Id" in headers)) {
    const cleanEnvClientId = sanitizeClientId(envClientId, "");
    if (cleanEnvClientId) {
      headers["X-VaaniSetu-Client-Id"] = cleanEnvClientId;
    }
  }
  return headers;
}

async function fetchJson(url, options = {}, env = process.env) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    const resp = await fetch(url, {
      redirect: "error",
      ...options,
      headers: buildHeaders(env, options.headers || {}),
      signal: controller.signal,
    });
    const text = await resp.text();
    let parsed;
    try {
      parsed = text ? JSON.parse(text) : {};
    } catch {
      parsed = { raw: text };
    }
    if (!resp.ok) {
      const detail =
        parsed && typeof parsed === "object" && "detail" in parsed
          ? parsed.detail
          : text;
      throw new Error(`HTTP ${resp.status} from ${url}: ${String(detail).slice(0, 300)}`);
    }
    return parsed;
  } finally {
    clearTimeout(timer);
  }
}

const ALLOWED_LOCAL_MEDIA_EXTENSIONS = new Set([
  ".wav",
  ".mp3",
  ".ogg",
  ".flac",
  ".m4a",
  ".aac",
  ".webm",
  ".opus",
  ".pdf",
  ".txt",
  ".md",
  ".markdown",
  ".csv",
  ".tsv",
  ".html",
  ".htm",
  ".docx",
  ".xlsx",
  ".pptx",
  ".odt",
  ".ods",
  ".zip",
  ".png",
  ".jpg",
  ".jpeg",
  ".webp",
  ".bmp",
  ".tif",
  ".tiff",
  ".gif",
]);

const BLOCKED_SECRET_SEGMENT_RE = /^(?:\.env(?:\..*)?|\.git|\.ssh|\.aws|\.gnupg|id_rsa|id_ed25519)$/i;
const WINDOWS_UNC_OR_DEV_PREFIX_RE = /^(?:\\\\|\/\/)/;
const WINDOWS_DOS_DEVICE_RE = /^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$/i;
const MAX_MCP_MESSAGE_BYTES = 32 * 1024 * 1024;
const MAX_MCP_HEADER_BYTES = 8192;

function assertSafeInputFilePath(rawOrResolvedPath) {
  const raw = String(rawOrResolvedPath || "").trim();
  if (!raw || raw.includes("\0")) {
    throw new Error("Blocked empty or NUL-byte file_path.");
  }
  if (WINDOWS_UNC_OR_DEV_PREFIX_RE.test(raw)) {
    throw new Error(`Blocked UNC/network share file_path for SMB security: ${raw}`);
  }
  const withoutDrive = raw.replace(/^[A-Za-z]:/, "");
  if (withoutDrive.includes(":")) {
    throw new Error(`Blocked alternate data stream or colon in file_path: ${raw}`);
  }
  const parts = raw.split(/[\\/]+/).filter(Boolean);
  for (const part of parts) {
    if (BLOCKED_SECRET_SEGMENT_RE.test(part)) {
      throw new Error(`Blocked hidden or secret path segment in file_path: ${part}`);
    }
  }
  const base = path.basename(raw);
  const baseNoExt = base.replace(/\.[^.]*$/, "");
  if (WINDOWS_DOS_DEVICE_RE.test(baseNoExt)) {
    throw new Error(`Blocked DOS reserved device filename in file_path: ${base}`);
  }
  if (base.startsWith(".") || /^(?:\.env|credentials(?:\.|$)|secrets(?:\.|$)|id_rsa|id_ed25519)/i.test(base)) {
    throw new Error(`Blocked hidden or secret file in file_path: ${base}`);
  }
  const ext = path.extname(base).toLowerCase();
  if (!ext || !ALLOWED_LOCAL_MEDIA_EXTENSIONS.has(ext)) {
    throw new Error(
      `Blocked unsupported or sensitive file extension (${ext || "none"}); only media/document inputs are permitted.`
    );
  }
}

async function loadBinaryInput({ b64Value, filePathValue, fallbackName, maxBytes }) {
  if (typeof b64Value === "string" && b64Value.trim().length > 0) {
    const clean = b64Value.replace(/^data:[^;]+;base64,/, "").trim();
    const maxEncodedLen = Math.ceil((maxBytes * 4) / 3) + 64;
    if (clean.length > maxEncodedLen) {
      throw new Error(`Encoded payload exceeds ${Math.round(maxBytes / (1024 * 1024))} MiB cap.`);
    }
    const buf = Buffer.from(clean, "base64");
    if (buf.length === 0) {
      throw new Error("Decoded base64 payload is empty.");
    }
    if (buf.length > maxBytes) {
      throw new Error(`Payload exceeds ${Math.round(maxBytes / (1024 * 1024))} MiB cap.`);
    }
    return { buffer: buf, safeName: sanitizeMultipartFilename(fallbackName || "upload.bin") };
  }

  if (typeof filePathValue === "string" && filePathValue.trim().length > 0) {
    const rawPath = filePathValue.trim();
    assertSafeInputFilePath(rawPath);
    const resolved = path.resolve(rawPath);
    assertSafeInputFilePath(resolved);
    let cur = resolved;
    for (let depth = 0; depth < 32; depth += 1) {
      const parent = path.dirname(cur);
      const isDarwinSysLink =
        process.platform === "darwin" && (cur === "/tmp" || cur === "/var" || cur === "/etc");
      if (!isDarwinSysLink) {
        const curStat = await fs.lstat(cur);
        if (curStat.isSymbolicLink()) {
          throw new Error(`Symlink inputs are blocked for security: ${cur}`);
        }
      }
      if (parent === cur) break;
      cur = parent;
    }
    const realResolved = await fs.realpath(resolved);
    assertSafeInputFilePath(realResolved);
    const lstat = await fs.lstat(realResolved);
    if (lstat.isSymbolicLink()) {
      throw new Error(`Symlink inputs are blocked for security: ${realResolved}`);
    }
    if (!lstat.isFile()) {
      throw new Error(`Path is not a regular file: ${realResolved}`);
    }
    if (lstat.size <= 0 || lstat.size > maxBytes) {
      throw new Error(
        `File size (${lstat.size} bytes) must be within 1..${maxBytes} bytes.`
      );
    }
    const buf = await fs.readFile(realResolved);
    return {
      buffer: buf,
      safeName: sanitizeMultipartFilename(fallbackName || realResolved),
    };
  }

  throw new Error("Provide either base64 bytes or a readable local file path.");
}

export async function callTool(name, args = {}, env = process.env) {
  const apiUrl = resolveApiUrl(env);
  const safeArgs = args && typeof args === "object" ? args : {};

  switch (name) {
    case "vaanisetu_resolve_hometown": {
      const query = String(safeArgs.query || "").trim();
      if (!query) {
        throw new Error("'query' is required for vaanisetu_resolve_hometown.");
      }
      const limit = Math.min(20, Math.max(1, Number(safeArgs.limit || 5)));
      const url = `${apiUrl}/v1/hometowns?q=${encodeURIComponent(query)}&limit=${limit}`;
      return await fetchJson(url, { method: "GET" }, env);
    }

    case "vaanisetu_translate_audio": {
      const { buffer, safeName } = await loadBinaryInput({
        b64Value: safeArgs.audio_b64,
        filePathValue: safeArgs.audio_path,
        fallbackName: safeArgs.filename || "voice_note.wav",
        maxBytes: MAX_AUDIO_BYTES,
      });
      const form = new FormData();
      form.append("file", new Blob([buffer]), safeName);
      form.append("target_lang", String(safeArgs.target_lang || "hi"));
      form.append("hometown", String(safeArgs.hometown || ""));
      form.append("src_lang", String(safeArgs.src_lang || "auto"));
      form.append("tone", String(safeArgs.tone || "natural"));
      form.append("domain", String(safeArgs.domain || "general"));
      form.append("response_format", "json");
      return await fetchJson(
        `${apiUrl}/v1/s2s/translate-audio`,
        { method: "POST", body: form },
        env
      );
    }

    case "vaanisetu_process_document": {
      const { buffer, safeName } = await loadBinaryInput({
        b64Value: safeArgs.file_b64,
        filePathValue: safeArgs.file_path,
        fallbackName: safeArgs.filename || "document.txt",
        maxBytes: MAX_DOC_BYTES,
      });
      let targetLang = String(safeArgs.target_lang || "hi").trim() || "hi";
      const hometown = String(safeArgs.hometown || "").trim();
      if (hometown) {
        try {
          const resolved = await fetchJson(
            `${apiUrl}/v1/hometowns?q=${encodeURIComponent(hometown)}&limit=1`,
            { method: "GET" },
            env
          );
          const matchCode = resolved?.matches?.[0]?.language?.code;
          if (matchCode) targetLang = String(matchCode);
        } catch {
          // Keep caller target_lang if hometown lookup fails cleanly.
        }
      }
      const form = new FormData();
      form.append("file", new Blob([buffer]), safeName);
      form.append("target_lang", targetLang);
      form.append("output_format", "all");
      form.append("redact_pii", safeArgs.pii_mask === false ? "false" : "true");
      form.append("translate", safeArgs.translate === false ? "false" : "true");
      return await fetchJson(
        `${apiUrl}/v1/documents/process`,
        { method: "POST", body: form },
        env
      );
    }

    case "vaanisetu_ask_document": {
      const documentText = String(safeArgs.document_text || "").trim();
      const question = String(safeArgs.question || "").trim();
      if (!documentText || !question) {
        throw new Error("'document_text' and 'question' are required.");
      }
      return await fetchJson(
        `${apiUrl}/v1/documents/qa`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            extracted_markdown: documentText,
            question,
            target_lang: String(safeArgs.target_lang || "hi"),
            speak_answer: false,
          }),
        },
        env
      );
    }

    case "vaanisetu_pack_catalog": {
      const filter = String(safeArgs.language_filter || "").trim().toLowerCase();
      const url = filter
        ? `${apiUrl}/v1/edge/packs?lang=${encodeURIComponent(filter)}`
        : `${apiUrl}/v1/edge/packs`;
      return await fetchJson(url, { method: "GET" }, env);
    }

    case "vaanisetu_classify_document": {
      const { buffer, safeName } = await loadBinaryInput({
        b64Value: safeArgs.file_b64,
        filePathValue: safeArgs.file_path,
        fallbackName: safeArgs.filename || "document.txt",
        maxBytes: MAX_DOC_BYTES,
      });
      const form = new FormData();
      form.append("file", new Blob([buffer]), safeName);
      if (Array.isArray(safeArgs.categories) && safeArgs.categories.length > 0) {
        form.append("categories", JSON.stringify(safeArgs.categories));
      }
      form.append("redact_pii", safeArgs.pii_mask === false ? "false" : "true");
      return await fetchJson(
        `${apiUrl}/v1/documents/classify`,
        { method: "POST", body: form },
        env
      );
    }

    case "vaanisetu_split_document": {
      const { buffer, safeName } = await loadBinaryInput({
        b64Value: safeArgs.file_b64,
        filePathValue: safeArgs.file_path,
        fallbackName: safeArgs.filename || "bundle.pdf",
        maxBytes: MAX_DOC_BYTES,
      });
      const form = new FormData();
      form.append("file", new Blob([buffer]), safeName);
      if (Array.isArray(safeArgs.categories) && safeArgs.categories.length > 0) {
        form.append("categories", JSON.stringify(safeArgs.categories));
      }
      form.append("redact_pii", safeArgs.pii_mask === false ? "false" : "true");
      return await fetchJson(
        `${apiUrl}/v1/documents/split`,
        { method: "POST", body: form },
        env
      );
    }

    case "vaanisetu_list_agents": {
      return await fetchJson(`${apiUrl}/api/v1/agents`, { method: "GET" }, env);
    }

    case "vaanisetu_auto_build_agent": {
      return await fetchJson(
        `${apiUrl}/api/v1/agents/auto-build`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            description: String(safeArgs.description || ""),
            language: String(safeArgs.language || "hi"),
            domain: String(safeArgs.domain || "general"),
            voice_persona: String(safeArgs.voice_persona || "charvi"),
          }),
        },
        env
      );
    }

    case "vaanisetu_speech_preferences": {
      const action = String(safeArgs.action || "get").toLowerCase();
      const validatedClientId = sanitizeClientId(safeArgs.client_id, "default");
      if (!validatedClientId) {
        throw new Error("Invalid client_id header value; permitted [A-Za-z0-9._:-]{1,64}.");
      }
      const clientHeaders = {
        "X-VaaniSetu-Client-Id": validatedClientId,
      };
      if (action === "update") {
        const body = {};
        if (safeArgs.default_output_language) {
          body.default_output_lang = String(safeArgs.default_output_language);
        }
        if (safeArgs.asr_mode) {
          body.asr_mode = String(safeArgs.asr_mode);
        }
        if (safeArgs.voice_persona) {
          body.voice_persona = String(safeArgs.voice_persona);
        }
        return await fetchJson(
          `${apiUrl}/api/v1/user/speech-preferences`,
          {
            method: "PUT",
            headers: { ...clientHeaders, "Content-Type": "application/json" },
            body: JSON.stringify(body),
          },
          env
        );
      }
      return await fetchJson(
        `${apiUrl}/api/v1/user/speech-preferences`,
        { method: "GET", headers: clientHeaders },
        env
      );
    }

    case "vaanisetu_analyze_ar_frame": {
      const { buffer, safeName } = await loadBinaryInput({
        b64Value: safeArgs.image_b64,
        filePathValue: safeArgs.image_path,
        fallbackName: safeArgs.filename || "frame.jpg",
        maxBytes: 5 * 1024 * 1024,
      });
      const form = new FormData();
      form.append("file", new Blob([buffer]), safeName);
      form.append("target_lang", String(safeArgs.target_lang || "hi"));
      if (safeArgs.hometown) {
        form.append("hometown", String(safeArgs.hometown));
      }
      form.append("scenario", String(safeArgs.scenario || "auto"));
      form.append("redact_pii", safeArgs.redact_pii === false ? "false" : "true");
      form.append("speak_cue", safeArgs.speak_cue === true ? "true" : "false");
      return await fetchJson(
        `${apiUrl}/api/v1/smart-frame/analyze-frame`,
        { method: "POST", body: form },
        env
      );
    }

    default:
      throw new Error(`Unknown VaaniSetu MCP tool: ${name}`);
  }
}

export async function handleJsonRpcMessage(msg, env = process.env) {
  if (!msg || typeof msg !== "object") {
    return {
      jsonrpc: "2.0",
      id: null,
      error: { code: -32600, message: "Invalid JSON-RPC request object" },
    };
  }

  const { id, method, params } = msg;
  const isNotification = id === undefined || id === null;

  if (method === "notifications/initialized" || method === "notifications/cancelled") {
    return null;
  }

  if (method === "initialize") {
    return {
      jsonrpc: "2.0",
      id,
      result: {
        protocolVersion: PROTOCOL_VERSION,
        capabilities: { tools: { listChanged: false } },
        serverInfo: {
          name: PACKAGE_NAME,
          version: PACKAGE_VERSION,
        },
      },
    };
  }

  if (method === "ping") {
    return { jsonrpc: "2.0", id, result: {} };
  }

  if (method === "tools/list") {
    return {
      jsonrpc: "2.0",
      id,
      result: { tools: VAANISETU_TOOLS },
    };
  }

  if (method === "tools/call") {
    const toolName = params?.name;
    const toolArgs = params?.arguments || {};
    try {
      const payload = await callTool(toolName, toolArgs, env);
      return {
        jsonrpc: "2.0",
        id,
        result: {
          content: [
            {
              type: "text",
              text: JSON.stringify(payload, null, 2),
            },
          ],
          isError: false,
        },
      };
    } catch (err) {
      return {
        jsonrpc: "2.0",
        id,
        result: {
          content: [
            {
              type: "text",
              text: err instanceof Error ? err.message : String(err),
            },
          ],
          isError: true,
        },
      };
    }
  }

  if (isNotification) {
    return null;
  }

  return {
    jsonrpc: "2.0",
    id,
    error: { code: -32601, message: `Method not found: ${String(method)}` },
  };
}

export async function runStdioServer(env = process.env) {
  let buffer = Buffer.alloc(0);

  const emit = (obj, useContentLength) => {
    if (!obj) return;
    const json = JSON.stringify(obj);
    if (useContentLength) {
      const byteLen = Buffer.byteLength(json, "utf8");
      process.stdout.write(`Content-Length: ${byteLen}\r\n\r\n${json}`);
    } else {
      process.stdout.write(`${json}\n`);
    }
  };

  const processBuffer = async () => {
    while (buffer.length > 0) {
      const strPreview = buffer.slice(0, 32).toString("utf8");
      if (/^Content-Length:/i.test(strPreview)) {
        const headerEnd = buffer.indexOf("\r\n\r\n");
        if (headerEnd === -1) {
          if (buffer.length > MAX_MCP_HEADER_BYTES) {
            emit({ jsonrpc: "2.0", id: null, error: { code: -32600, message: "MCP header exceeds 8 KiB cap" } }, true);
            buffer = Buffer.alloc(0);
          }
          return;
        }
        const headerStr = buffer.slice(0, headerEnd).toString("utf8");
        const match = /Content-Length:\s*(\d+)/i.exec(headerStr);
        if (!match) {
          buffer = buffer.slice(headerEnd + 4);
          continue;
        }
        const length = Number(match[1]);
        if (!Number.isSafeInteger(length) || length < 0 || length > MAX_MCP_MESSAGE_BYTES) {
          emit({ jsonrpc: "2.0", id: null, error: { code: -32600, message: "MCP Content-Length exceeds 32 MiB cap" } }, true);
          buffer = Buffer.alloc(0);
          return;
        }
        const bodyStart = headerEnd + 4;
        if (buffer.length < bodyStart + length) return;
        const bodyBytes = buffer.slice(bodyStart, bodyStart + length);
        buffer = buffer.slice(bodyStart + length);
        try {
          const msg = JSON.parse(bodyBytes.toString("utf8"));
          const res = await handleJsonRpcMessage(msg, env);
          emit(res, true);
        } catch (err) {
          emit(
            {
              jsonrpc: "2.0",
              id: null,
              error: { code: -32700, message: `Parse error: ${err}` },
            },
            true
          );
        }
      } else {
        const newlineIdx = buffer.indexOf("\n");
        if (newlineIdx === -1) return;
        const line = buffer.slice(0, newlineIdx).toString("utf8").trim();
        buffer = buffer.slice(newlineIdx + 1);
        if (!line) continue;
        try {
          const msg = JSON.parse(line);
          const res = await handleJsonRpcMessage(msg, env);
          emit(res, false);
        } catch (err) {
          emit(
            {
              jsonrpc: "2.0",
              id: null,
              error: { code: -32700, message: `Parse error: ${err}` },
            },
            false
          );
        }
      }
    }
  };

  let chain = Promise.resolve();
  let abortedOversize = false;
  process.stdin.on("data", (chunk) => {
    if (abortedOversize) return;
    const nextChunk = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    if (buffer.length + nextChunk.length > MAX_MCP_MESSAGE_BYTES + MAX_MCP_HEADER_BYTES) {
      abortedOversize = true;
      buffer = Buffer.alloc(0);
      emit(
        { jsonrpc: "2.0", id: null, error: { code: -32600, message: "MCP stdin frame exceeds 32 MiB cap" } },
        true
      );
      return;
    }
    buffer = Buffer.concat([buffer, nextChunk]);
    chain = chain.then(() => processBuffer());
  });
  await new Promise((resolve) => {
    process.stdin.on("end", () => chain.then(resolve));
    process.stdin.resume();
  });
}

export async function probeHealth(env = process.env) {
  const apiUrl = resolveApiUrl(env);
  return await fetchJson(`${apiUrl}/health`, { method: "GET" }, env);
}
