# VaaniSetu Enterprise & OEM Integration Specification (`v2.0.0-web`)

> **Owner:** Quantum Mind Network (`https://www.quantummindnetwork.com`) · `ankit.srivastava@quantummindnetwork.com`  
> **Deployment Topologies:** Mobile Offline SDK (Android/iOS FFI) · On-Premises Docker/L4 Appliance · Private Cloud WebSocket Relay

---

## 1. Architecture Tiers & Deployment Modes

| Deployment Topology | Compute Target | Peak Footprint | Typical Turn Profile | Use Case |
| --- | --- | --- | --- | --- |
| **Tier 2 Mobile Offline SDK (`EdgeS2SEngine`)** | Android ARM64 / iOS Metal (`>= 4 GB` RAM) | `188.44 MB`/lang ASR + `330.67 MB` CT2 INT8 MT + `197 MB` Mithi TTS | ASR CPU RTF `0.17–0.26` · Zero internet required | Hospital OPD counters, ambulances, highways, factories |
| **Local Hybrid Workstation (`local_rtx_8gb`)** | NVIDIA 8 GB GPU (`CUDA 12.x`) | **`<= 5.5 GB` Peak VRAM** (`Silero VAD` CPU + `IndicConformer`/`IndicTranscribe` + `CT2 INT8` + `Mithi v1 Flash`) | Live WebSocket streaming + Cloudflare Tunnel | Kiosk hubs, clinics, branch counters, VC live demos |
| **Serverless Scale-to-Zero Cloud (`cloud_l4`)** | Google Cloud Run NVIDIA L4 (`24 GB` VRAM, `32 GiB` RAM) | Read-only GCS FUSE `/cache/models` (`17.56 GiB`) | Full 22×22 + English streaming with `--min-instances 0 --max-instances 1` | Multi-city roaming & high-concurrency cloud spillover |

---

## 2. Streaming WebSocket Protocol (`/v1/s2s/stream`)

**Connect URI:**
```text
wss://<host>/v1/s2s/stream?hometown=Madurai&target_lang=ta&speaker=auto&tone=polite&domain=medical
```

### Query & Config Controls
- **`hometown` / `target_lang`:** Any Indian city, 6-digit PIN code (`208001`, `625001`, `795001`), language name, or ISO-639 code across all 22 scheduled languages + English.
- **`tone`:** `neutral`, `polite` (respectful forms like *आप* / *நீங்க* / *మీరు*), or `casual`.
- **`domain`:** `general`, `medical` (OPD, ICU, BP, ECG, SpO2, CT scan), `travel` (PNR, IRCTC, auto-rickshaw, platform), or `banking` (UPI, KYC, IFSC, NEFT, IMPS, RTGS, Aadhaar, PAN, OTP).

### Frame Flow
1. **Inbound Binary Frames:** `16 kHz` mono little-endian `PCM16` (`1024` bytes / `32 ms` recommended, `64 KiB` max frame safety limit).
2. **Inbound JSON Control Messages:**
   - `{"type": "config", "hometown": "Chennai", "tone": "polite", "domain": "medical"}` -> server replies with `config_ack`.
   - `{"type": "flush"}` -> flushes buffered VAD audio immediately on button release.
   - `{"type": "barge_in"}` -> cancels active TTS streaming turn & replies with `barge_in_ack`.
3. **Outbound Server Frames:**
   - `{"type": "ready", ...}`
   - `{"type": "lid", "lang": "hi", "confidence": 0.99, ...}`
   - `{"type": "asr", "text": "...", "lang": "hi", "asr_ms": ...}`
   - `{"type": "mt", "text": "...", "src_flores": "hin_Deva", "tgt_flores": "tam_Taml", "mt_ms": ...}`
   - Binary `24 kHz` mono `PCM16` synthesized audio frames -> `{"type": "audio_end", "cancelled": false}` -> `{"type": "metrics", "asr_ms": ..., "mt_ms": ..., "tts_ms": ..., "ttfa_ms": ..., "profile": ..., "domain": ...}`.

---

## 3. REST Control, Pack Catalog & DPDP Privacy Endpoints

| Endpoint | Method | Purpose | Security & SLA |
| --- | --- | --- | --- |
| `/health` | `GET` | Fast `< 50 ms` container readiness (`status`, `version`, `profile`, `license_mode`, `zero_disk_audio`, `cc_by_nc_blocked`) | Always open, zero model loading |
| `/warmup` | `GET` | Single-flight (`asyncio.Lock`) GPU model warm-up returning `models_loaded` & `gpu` label | Enforces `ALLOWED_ORIGINS` (`403`) or `X-API-Key` + `4 req/min/IP` (`429`) |
| `/v1/languages` | `GET` | Returns canonical metadata for all 23 supported languages (native scripts, RTL flag, voices, tier) | Public read-only |
| `/v1/hometowns?q=<pin_or_city>` | `GET` | Offline/edge-matched PIN & city resolver | Public read-only |
| `/v1/edge/packs` | `GET` | Serves verified SHA-256 mobile offline pack manifest (`phase3_pack_manifest.json`) | Rate-limited `120 req/min/IP` |
| `/v1/feedback/preference` | `POST` | Text-only anonymized translation rating/correction (rejects audio payloads & auto-scrubs PII) | Optional opt-in (`telemetryOptIn`) |
| `/v1/s2s/translate-audio` | `POST` | Multipart voice-note S2S translation (`.wav`/`.ogg`/`.mp3`/`.m4a`/`.webm`, `<= 10 MiB`, `<= 120s`), magic-byte guarded | `0 bytes` on disk · `415` on spoofed non-audio |
| `/v1/documents/process` | `POST` | Multimodal Document AI returning Markdown, `page_index_summary`, `[x0, y0, x1, y1]` `bounding_boxes`, and RAM `page_previews` (supports PDF, images, Office, & `.zip` batch + `page_range`) | `<= 15 MiB` · `0 bytes` on disk |
| `/v1/documents/templates` | `GET` | Lists 12 built-in Indian Document AI extraction templates (GST Invoice, Aadhaar, PAN, OPD Rx, Lab, PO, etc.) | Read-only · `0 bytes` on disk |
| `/v1/documents/extract` | `POST` | Custom schema field extraction (`fields_schema` or `template_id`) returning `null` for missing values & linked bboxes | DPDP PII masked · `0 bytes` on disk |
| `/v1/documents/classify` | `POST` | Zero-shot document classification against custom `{type, description}` categories with confidence & signals | `0 bytes` on disk |
| `/v1/documents/split` | `POST` | Split multi-page PDF or verified `.zip` bundle into contiguous typed page segments | Zip-slip/bomb guarded · `0 B` disk |
| `/v1/documents/translate-batch` | `POST` | Extract once and translate into `1–5` Indian languages simultaneously preserving PII redaction | `0 bytes` on disk |
| `/v1/documents/export` | `POST` | Stateless RAM export to `.docx`, `.xlsx` (`openpyxl`), print-HTML, `.md`, `.json`, or `.csv` | `X-VaaniSetu-Disk-Bytes: 0` |

---

## 5. Agent & Developer MCP Integration (`packages/vaanisetu-mcp`)

Run `npx vaanisetu-mcp` (`Node.js >= 18`, zero third-party npm dependencies) over stdio JSON-RPC 2.0 exposing 10 tools:
- `vaanisetu_resolve_hometown`
- `vaanisetu_translate_audio`
- `vaanisetu_process_document`
- `vaanisetu_ask_document`
- `vaanisetu_pack_catalog`
- `vaanisetu_classify_document`
- `vaanisetu_split_document`
- `vaanisetu_list_agents`
- `vaanisetu_auto_build_agent`
- `vaanisetu_speech_preferences`

---

## 4. Security & Governance Guarantees
- **Credit & GPU DoS Defense:** Per-IP sliding-window WebSocket start limit (`12/hr/IP`), single-GPU execution serialization (`asyncio.Semaphore(1)`), `WS_IDLE_TIMEOUT_SEC=90`, and `WS_MAX_SESSION_SEC=300` (`session_limit`).
- **Zero-Disk Audio Compliance (DPDP Act 2023):** Audio buffers live strictly in ephemeral RAM/CPU-GPU tensors and are cleared immediately upon turn completion, barge-in, or disconnect.
- **Commercial IP Clean Mode:** Set `VAANISETU_LICENSE_MODE=commercial_clean` to restrict runtime strictly to `MIT` / `Apache-2.0` weights (`Silero VAD` + `IndicConformer` + `IndicTrans2 CT2 INT8` + `Mithi v1 Flash`).
