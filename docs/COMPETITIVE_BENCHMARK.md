# VaaniSetu Competitive Benchmark Matrix (December 2026)

> **Scope:** Honest engineering comparison across offline execution, all 22 scheduled Indian languages, unit economics, and DPDP compliance—grounded strictly in verified VaaniSetu repository measurements.

| Dimension | **VaaniSetu (`Quantum Mind Network`)** | **Google Translate + Gemini 4 Live** *(Dec 2026)* | **Sarvam AI** | **Bhashini** |
| --- | --- | --- | --- | --- |
| **True Offline Mobile S2S (Airplane Mode)** | **Yes** (`sherpa-onnx` IndicConformer INT8 `188.44 MB`/lang + CT2 INT8 `330.67 MB` + Mithi `197 MB`) | Tightly restricted (offline text/camera across 59 langs; offline live S2S locked to flagship Pixel Hindi–English) | Cloud API focus | Cloud API / public research focus |
| **22 Scheduled Direct Indic-to-Indic** | **Yes (`22×22 + En`):** Direct Indic-Indic CT2 INT8 (`0.00%` chrF++ quantization drop) without English pivot | Global 70+ live speech langs optimized around major hubs; uneven depth on Santali, Bodo, Dogri, Maithili, Manipuri | Strong on top ~10–11 Indian languages | Broad academic coverage via heterogeneous endpoints |
| **UX for Tier-2/3 & Non-Literate Users** | **Hometown / 6-digit PIN picker once** + 100% Auto-LID + Offline OPD/Travel Quick Phraseboard + 180° Face-to-Face Split | Multi-mode UI (Text / Camera / Conversation / Headphone Live Translate) | Developer SDKs & enterprise bots | Portal / developer utility APIs |
| **Verified Edge CPU Latency** | ASR CPU RTF **`0.17–0.26`** (`3.9–5.8×` faster than real-time) · MT CPU **`511–1123 ms`** | Sub-2s cloud streaming *(requires online connection)* | Cloud API streaming (~500–900 ms) | Variable across third-party backends |
| **Air-Gapped On-Prem / Hospital Kiosk** | **Yes** (RAM-only audio, `VAANISETU_LICENSE_MODE=commercial_clean` MIT/Apache-2.0 stack + Docker) | No (consumer app & cloud-only APIs) | Enterprise contracts / VPC cloud | Public internet APIs |
| **DPDP Act 2023 Audio Governance** | **`zero_disk_audio: true`**, no cloud audio persistence, PII auto-redaction (`[REDACTED_PHONE]`, `[REDACTED_ID]`, `[REDACTED_UPI]`) before optional text RL export | Cloud speech retention / account telemetry settings | Tenant cloud logs / contracts | Varies by integrating agency |
| **Vertical Glossaries & Counter Mode** | Built-in **`Medical OPD`**, **`Travel`**, **`Banking/KYC`** (`< 1 ms` glossary engine) + **Ambient Noise Shield** + **180° Split View** | General-purpose conversational & headphone focus | Custom enterprise voice agents | General domain models |
| **Unit Economics (1M translated turns)** | **`~$0` marginal COGS** on Edge Tier 1/2 (`$0` per active offline phone); Cloud L4 scales to zero (`min-instances=0`) | Subsidized consumer loss leader / standard Cloud API per-char + STT/TTS billing | Usage-based INR per-minute / API tier | Public grant-subsidized shared capacity |

---

## Key Competitive Defensibility Summary
1. **Offline + Air-Gapped Wedge:** Hospitals, transport depots, rural clinics, and factories cannot depend on uninterrupted 4G/5G or send sensitive citizen voice outside premises. VaaniSetu runs identically offline on `$120` Android phones via verified `188 MB` per-language ASR + `331 MB` shared `22×22` INT8 MT packs.
2. **Instant Counter UX Beats Feature Bloat:** Replacing source/target language dropdown anxiety with **6-digit PIN / Hometown selection**, **Offline Emergency/OPD Phraseboard**, and **180° Face-to-Face split display** enables zero-training counter adoption.
3. **IP Compliance Built Into Runtime Code:** Enforced `validate_model_license()` circuit breaker (`CC-BY-NC` blocked) and strict **`commercial_clean`** (`MIT` + `Apache-2.0`) execution profile eliminate procurement blockers during B2B diligence.


---

## Phase 13 Update — Multimodal Voice + Document AI Parity

| Capability Matrix | Sarvam Document AI | Bhashini API | **VaaniSetu Voice + Document AI** |
| :--- | :--- | :--- | :--- |
| **Multimodal Ingestion** | PDF + Image | Voice-only / separate REST | **Unified Voice (16/24 kHz) + PDF / Camera OCR / Pipe-Tables / Paste** |
| **24 kHz Voice Read-Aloud of Docs** | Separate API bill | Separate | **Built-in `/v1/documents/speak` + in-app `Read Aloud` player** |
| **DPDP Zero-Disk & PII Redaction** | Cloud retention risk | Unspecified | **`0 bytes stored on disk` RAM-only + auto-masks Aadhaar, UPI, Phone & PAN** |
| **Offline Airplane Mode + Desktop GPU** | Cloud-only | Cloud-only | **Runs on Local RTX 8 GB GPU (`$0` cloud) + Web PWA + Android/iOS packs** |


---

## Phase 14 Update — Blur-Resilient 4-Stage Multimodal + ID + Picture AI (`97.44` Open-Weight Stack)

- **Blurry Scan & Glare Restoration:** Adaptive Laplacian blur scoring, 4-point contour dewarp, LAB CLAHE glare fix, and gentle unsharp masking beat raw cloud OCR on low-light Indian camera captures while protecting Devanagari *shirorekha* & *matras*.
- **Open-Weight Layout & Strict JSON Routing:** Pairs zero-GPU **Stage 0** (`PyMuPDF` / `python-docx` / `openpyxl` / `python-pptx` / HTML) with pluggable **`PaddleOCR-VL-1.8` (`97.44` OmniDocBench v1.6 vs. Sarvam Vision 2.1 `94.97`)** and **`Ollama glm-ocr:q8_0` (`1.8 GB` VRAM)** + deterministic **`RapidOCR` CPU fallback**.
- **Deterministic Indian Verification BEFORE DPDP Masking:** Runs Verhoeff 12-digit ID checksum, PAN structure, GSTIN mod-36 check digit, and Subtotal + CGST/SGST/IGST arithmetic verification in RAM before scrubbing every PII identifier cleanly.
- **Native Mobile Camera & Cross-Platform Doc Upload:** Live camera scan (`image_picker`) + PDF/Image/Office picker (`file_selector`) across Android APK, iOS IPA, and Web PWA paired with **`GENERAL_PICTURE`** visual scene extraction and 24 kHz Voice Read-Aloud.


---

## Phase 16 Update — Interactive BBox Grounding, OS Share Sheet & Zero-Dep MCP (`v1.4.0`)

- **Beats Sarvam Document AI Layout Transparency:** Stage 0.2 **Page-First Relevance Indexer** (`page_index_summary`), normalized `[x0, y0, x1, y1]` `bounding_boxes` with confidence tiers (`high` / `medium` / `review`), RAM-only JPEG `page_previews`, and interactive clickable `_BBoxOverlayPainter` canvas across PDFs, scans, and samples.
- **Beats Google Translate Viral OS Capture (`Android + Web`):** Native Android `MethodChannel` wiring `ACTION_SEND` (`audio/*`, `image/*`, `application/pdf`) + `ACTION_PROCESS_TEXT` (`text/plain`), RAM-only `POST /v1/s2s/translate-audio` (`.wav`, `.ogg`/`.opus`, `.mp3`, `.m4a`, `.webm`), Web **`Translate Voice Note`** button, and Hometown **`Hear Welcome Guide`**.
- **Beats Bolna Developer DX:** Zero-dependency Node.js 18+ ESM MCP server & CLI (`packages/vaanisetu-mcp`, `npx vaanisetu-mcp`) exposing all 5 VaaniSetu S2S, Voice-Note, Document AI, Q&A, and Pack Catalog tools over stdio JSON-RPC 2.0.


---

## Phase 17 Update — Full Sarvam Document AI 5-Pillar Parity + VaaniSetu Advantages (`v1.5.0`)

- **5-Pillar Workflow Parity (`Parse` · `Extract` · `Classify` · `Split` · `Translate`):** Custom schema field extraction with honest `null` for absent values, zero-shot category classification with confidence + signals, multi-page PDF/ZIP bundle splitting (`zip-slip` + `<= 15 MiB` zip-bomb guarded), simultaneous `1–5` Indian language document translation, `12` ready-to-use Indian workflow templates, and multi-sheet `.xlsx` Excel RAM export.
- **Zero-Disk & Developer Advantage Over Sarvam Document AI:** Built-in interactive `5`-task workbench with in-place editing, live `[x0, y0, x1, y1]` canvas grounding, `24 kHz` voice read-aloud, `View API Code` (`cURL` / `Python` / `JS` / `vaanisetu-mcp`), and 10-tool stdio MCP (`vaanisetu_classify_document`, `vaanisetu_split_document`, `vaanisetu_list_agents`, `vaanisetu_auto_build_agent`, `vaanisetu_speech_preferences`).

---

## Phase 18 Update — 100% Own-Model Unified Platform (Sarvam + Bolna Merge, 3D WebGL & 12-Gate Harness, `v1.6.0-web`)

- **100% Own-Model `ModelRegistry` & `InferenceGateway` (`0` Third-Party SaaS Proxies):** Unifies Silero VAD, IndicConformer / Indic-Transcribe ASR, clause-streaming CT2 IndicTrans2 MT, Mithi v1 / Indic-Speak 24 kHz TTS, GLM-OCR Document VLM, and VaaniSetu's Own Graph Planner with 5 ASR modes (`transcribe`, `translate`, `verbatim`, `translit`, `codemix`) and cross-platform `/api/v1/user/speech-preferences`.
- **Bolna-Parity+ Voice Agent Studio + TRAI Compliance:** Visual node-edge state-machine builder, natural-language Auto-Build, Turn-by-Turn Waterfall Insights + 1-Click A/B Prompt Verification, Turnkey Browser/Twilio/Plivo/Exotel/BYO-SIP CSV campaigns, and strict **India TRAI `09:00-21:00 IST` + DND** enforcement.
- **Content Studio, Lazy 3D WebGL Acoustic Orb & Technical SEO:** Embedded voice persona preview, DPDP-consent clone workflow, Developer Playground, lazy Three.js 22-script ring orb with Lite 2D toggle, semantic pre-rendering, and **12/12 Evaluation & Security Harness Gates**.

---

## Phase 19 Update — Clean-Room `rea-agents` UX Audit, Flagship Stitch Showcase, Uncached Streaming Optimization & 14-Gate Harness (`v1.7.0-web`)

- **Clean-Room `morluto/rea` (`rea-agents`) Competitive UX Grounding:** Audited `sarvam.ai`, `sarvam.ai/products/document-ai`, and `bolna.ai` DOM + HAR timing topologies strictly inside isolated `D:\rea_lab` (`D:\rea_lab\benchmarks\phase19_comparison.json`), pairing `Instrument Serif` editorial headlines with `JetBrains Mono` tabular telemetry and centered 1200px Bento grids while preserving zero-proxy sovereignty.
- **Zero-Defect Visual Polish & 4-Tab Content/Dubbing Studio:** Replaced blank Insights screens with KPI summary cards + color-coded VAD/ASR/Planner/MT/TTS waterfall bars, eliminated AppBar pill clipping across narrow mobile/desktop viewports, moved WebGL Three.js locally to `vendor/three.min.js` under strict `script-src 'self'` CSP, and added per-block Dubbing regeneration (`/api/v1/studio/dub-line`) plus SQLite WAL metadata durability (`VaaniStateStore`, `0 B` audio on disk).
- **14/14 Harness Gates & Sub-Second Streaming Pipeline:** Added multi-model CT2 LRU caching, `first_max_chars=16` Chunk-1 streaming, `cache_bypass=true` uncached RTX benchmarking, WebSocket call barge-in, and **Gates 13 & 14** (`14/14` passing).

---

## Phase 20 Update — Web Finalization (`v1.8.0-web`) · `15/15` Harness Gates

- **Auto-Heal Cloudflare KV Resolution & Clean UX:** Automatic cache-busted retry on stale tunnel hosts + `Reconnect` controls across `Home`, `Speak`, `Docs`, `Agents`, and `Studio`.
- **Dual-Hypothesis EN↔Indic Auto-LID & Overlapped Clause S2S:** Simultaneous `"hi"`/`"en"` CTC hypothesis selection eliminates phonetic Devanagari failures on English speech, while overlapped Clause 0 MT->TTS keeps uncached `hi -> ta` streaming sub-second on RTX 4060.
- **Bundled OFL Fonts, GLSL Plasma 3D Orb & Full Studio/Agents Bento Polish:** Self-contained OFL `.ttf` typography + unclipped GLSL sphere orb + 22-language Content Studio `.wav` export deck + full-width Agents KPI & Extracted Slots JSON Bento (**15/15** Harness Gates).

---

## Phase 21 Update — Final Web RC Polish (`v1.9.0-web`) · `16/16` Harness Gates

- **Zero-Defect Web RC Across All 7 Tabs:** Custom `_DocTogglePill` eliminating CanvasKit Devanagari chip clipping, returning-browser `prefs_schema_version=2` auto-migration to `Mode: S2S Translate`, idempotent agent deduplication + `DELETE /api/v1/agents/{id}`, Studio externalized label + scenario chips, and 5-pill single-row Home Trust Strip.
- **Deterministic Indian ASR Lexicon & Early Clause-1 Split:** `normalize_indian_asr_text` + `first_max_words=3` clause overlap keeping live RTX 4060 uncached S2S sub-second (`648 ms` conversational `hi->ta`, `799 ms` `en->hi`), verified across **16/16** Eval Harness Gates.

---

## Stabilization & Latency Architecture Pass (`O(N)` Hot Paths & Flagship Web UX)

- **Confidence-Gated Document VLM (`_should_invoke_vlm`):** Crisp RapidOCR extractions (`>= 40` chars, mean confidence `>= 0.78`, sharp frame, non-`GENERAL_PICTURE`) skip redundant `glm-ocr:q8_0` (`keep_alive="10m"`) HTTP roundtrips under `VAANISETU_VLM_MODE=auto`, reserving VLM compute strictly for blurry scans, sparse/low-confidence images, and natural photos.
- **Zero-Allocation `O(N)` Text & Romanization Pipeline:** `RegisterToneAdapter.normalize_glossary` and `post_process_mt` now run single-pass precompiled regex matchers, and `transliterate_indic_to_latin` uses `str.translate(_INDIC_ROMAN_TRANS_TABLE)` in C instead of `O(K * N)` per-turn pattern loops.
- **Parallel Multi-Page Streaming SSE (`/v1/documents/process-stream`) & Real Coordinate Grounding:** Bounded `ThreadPoolExecutor` PDF/ZIP execution streams Page 1 previews/boxes before remaining pages finish; structured-JSON VLM decoding + `_align_fields_to_bboxes` project normalized `[x0, y0, x1, y1]` coordinates directly onto uploaded image overlays.
- **Adaptive Token-Bucket Rate Limiting (`AdaptiveTokenBucketRateLimiter`):** Isolates `heavy_doc` upload DoS quotas (`/process`, `/process-stream`, `/split`) from `lightweight_tts` (`/v1/documents/speak`) and `studio_translate` (`120/min`), eliminating `429` bursts across multi-language loops. Also accepts plain field-name arrays cleanly in `POST /v1/documents/extract` (`fields_schema`).
- **Auto-Template Schema Routing & Honest Error Surfaces:** Uploaded IDs/bills (`ID_AADHAAR`, `ID_PAN`, `GST_INVOICE`, etc.) auto-bind to the matching extraction template via `resolveTemplateForDocCategory`, single-pass layout parsing avoids duplicate parse overhead, async verification scripts offload file I/O with `asyncio.to_thread`, and frontend modules clean up WebSocket/mic handles on unmount while surfacing real backend errors without silent fallback masks.
- **CUDA-Warmed RapidOCR, Unified ID Taxonomy, Client Canvas Downscaling & Named Tunnel Provisioning:** Shared RapidOCR singleton pre-warms ONNX `CUDAExecutionProvider` via PyTorch `cuDNN 9` DLLs inside `/warmup`; `Classify`, `Parse`, and backend `/v1/documents/extract` unify on `ID_AADHAAR`/`ID_PAN`/`ID_PASSPORT_DL` with `"auto"` schema inference; same-origin Web Worker downscales `>2400px` mobile photos before upload; and `setup_named_tunnel.ps1` + `start_vc_demo.ps1` wait for `/health` `200` before updating Cloudflare KV.
- **400-Case Multi-Format Stress Hardening (`100` Images + `100` Docs + `100` PDFs + `100` IDs = `400/400` Pass):** Enforced per-page PII masking (`redact_boxes_inplace`) on every SSE `event: page` frame, eliminated duplicate Stage 0.5 CV passes (`352.95 ms` avg PDF, `47.77 ms` avg ID, `8.89 ms` avg Office/text/ZIP), pre-downscaled `>2400px` API images before OpenCV filters, and hardened corrupt Office/PDF (`400`), encrypted PDF (`422`), and empty ZIP (`400`) paths cleanly with honest crimson upload error recovery in Web UI.
- **O(1) PDF Chunk Worker RAM, Bounded PDF/ZIP VLM Concurrency & Client Stream Abort Backpressure:** Replaced upfront multi-page `Pixmap` buffering with `_process_pdf_chunk()` shared `fitz.open()` handles + adaptive JPEG decode (`>5`-page scanned PDFs), serialized concurrent GPU VLM inference behind `_VLM_CONCURRENCY_SEM = BoundedSemaphore(1)` with `compute_batch_vlm_deadline()` shared across both PDFs and multi-ID `.zip` batches (`>4` IDs), wired end-to-end `AbortController` + SSE `reader.cancel()` across pillar/file/language/speak transitions inside `DocumentAiPage.tsx`/`apiClient.ts`, and added `setup_named_tunnel.ps1 -AutoZone` Cloudflare DNS zone discovery.
- **Full-Stack Security/Quality Audit & Multi-Format 400-Case Hardening:** Added multi-frame TIFF, GIF, BOM/CP1252 text decoding, structured `.csv`/`.tsv`/`.json` Markdown/KV conversion, and `process_document_or_zip()` across all 5 pillars (`400/400` expanded multi-format stress pass: docs `6.3 ms`, IDs `45.1 ms`, PDFs `344.96 ms`, images `460.96 ms`); eliminated all `S110`/`S608`/`FAST002` lint & security warnings; removed dead exports/classes; and fixed `DocumentAiPage`/`HomePage`/`ContentStudioPage` UI error & state consistency bugs (`198/198` zero-warning `pytest`, `23/23` Vitest, `19/19` harness gates).
- **Fixed `$0` Cloudflare Worker API/WSS Gateway, Persistent Ollama HTTP Keep-Alive Pool & Strict ESLint 10 Gate:** Deployed `deploy/cf_worker_gateway` (`https://vaanisetu-api.hukum-ki-tikki.workers.dev`) reading `active_backend_ws` from `VAANISETU_RUNTIME` KV with private-CIDR SSRF guards; added thread-safe `httpx.Client` keep-alive pooling (`_get_vlm_http_client`) for Ollama `glm-ocr:q8_0`; added OAuth auto-refresh to `setup_named_tunnel.ps1 -AutoZone`; and enforced `tsc --strict` + ESLint 10 (`--max-warnings 0`) + Vitest in `web_platform` and GitHub CI (`0` production audit vulnerabilities).
- **Pipeline Stabilization, `O(F+B+L)` Schema Extraction & End-to-End Timeout/Contract Fixes:** Fixed `RequestTimeoutError` vs `AbortError` separation so Document AI uploads never silently stall or skip self-heal; aligned `Split Bundle`, `translate-batch`, and `/capabilities` (20 formats) contracts across backend and UI; prevented medical template leakage onto arbitrary uploaded files (`template_id='auto'`); wired SSE `cancel_event` cooperative teardown; cleared `ContentStudioPage`/`VoiceAgentsPage` state/error bugs; removed Modal URL KV overwrite in `start_vc_demo.ps1`; and eliminated all 31 strict Ruff (`BLE001`/`S110`/`FURB167`) findings.
- **Phase 27 Full-Stack Audit, Security Hardening & Live RTX 4060 `400/400` Verification:** Fixed white-paper false glare & double VLM timeout blocking crisp image OCR (`>45s` timeout -> `909 ms` wall / `574.24 ms` p50 across 100 images & `697.53 ms` p50 across 100 Indian IDs; `400/400` live uploads in `53.83s`); rewrote `agent_test_call_ws` non-blocking background TTS streaming (`6028.8 ms` -> `3.51 ms` p50 opening turn, `< 3 ms` `barge_in_ack`); enabled thread-local persistent SQLite WAL connections (`87.53s` -> `37.81s` across `208` pytest cases); hardened `SecurityPolicy.extract_client_ip` (trusted-proxy XFF validation), bounded rate-limiter eviction, `tts_preview` `json.dumps`, and `cf_worker_gateway` CGNAT/ULA/CORS/502 handling; fixed Light-mode theme flash, Navbar hover+click menu conflict, `EdgePacksPage` language search & Bundles filter, `DocumentAiPage` PII toggle reactivity, `VoiceAgentsPage` non-hospital graph hydration & dynamic domain selector, and legacy `/edge.html` SPA redirect.
