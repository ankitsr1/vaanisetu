# AGENTS.md — VaaniSetu Engineering Constitution

## 1. Model Routing & Reasoning Policy
- **Architect / Auditor (`gemini-4-carbon`, high thinking):** System architecture, security (`CWE`) audits, schema contracts, root-cause diagnosis, and final diff review.
- **Builder / Worker (`gemini-4-hydrogen`, medium/high thinking):** Scoped backend/frontend implementation, WebGL/UI components, and test authoring inside assigned file boundaries.
- **Fast Utility (`gemini-4-neon`):** Log compression, Markdown sync, and mechanical formatting.
- **Determinism Rule:** Enforce strict Pydantic v2 and TypeScript `--strict` schemas plus local deterministic verification after every edit.

## 2. Hard Project Invariants (Non-Negotiable)
1. **100% Own & Commercial-Clean Stack:**
   - Zero third-party AI proxies (`third_party_ai_proxies: 0`).
   - Zero AGPL libraries (`0` Ultralytics/YOLO) and zero external JS/3D CDNs in `web_platform/`.
   - Keep `NO_TORCH_OK` intact (`backend.app` and core pipelines must import cleanly when `torch` is absent).
2. **Public IP & Model Stealth (`Gate 27`):**
   - Never expose internal model weights, quantization tags, inference runtimes, local ports (`127.0.0.1`), tunnel domains, or GPU hardware names in `web_platform/src/`, `web_platform/dist/`, `llms.txt`, `_middleware.js`, `server.mjs`, `cf_worker_gateway/src/index.js`, or unauthenticated public API JSON.
3. **Complexity & Modularity Ceilings:**
   - Hot-path lookups, rate/stream guards, short-reply classification, and caches MUST be O(1) amortized.
   - Batch and stream processing MUST be single-pass O(n) with bounded memory (`<= 50,000` records/serials, `0 B` raw audio/image/document disk persistence).
   - Keep `backend/api/ws_stream.py` under `420` lines (`Gate 19`) and every Smart Frame React file under `300` lines (`Gate 22`).
   - Zero literal backticks inside `web_platform/src/**/*.{ts,tsx}` prose, zero TypeScript `any` or `@ts-ignore`, and `0` Python/Dart AST import cycles.
4. **Repository & Mobile Freeze Boundaries:**
   - Git-tracked repository footprint MUST stay `<= 15 MB` (`Gate 1`).
   - `WEB_ONLY_FREEZE`: Do NOT modify `app_mobile_web/android/` or `app_mobile_web/ios/`, and do NOT create `v*` release tags unless explicitly requested.
   - Any Blender `.glb` hardware assets added under `web_platform/public/models/` MUST first be Draco + KTX2 compressed cleanly (`< 350 KB`) via `@gltf-transform/cli`.
5. **Security & Subprocess Baseline:**
   - Zero bare `except:` or swallowed `catch {}` blocks, zero `shell=True` subprocess calls, strict SSRF outbound URL guards (`is_safe_outbound_http_url`), strict Client CSV formula sanitization, and `0` High/Critical `npm audit --omit=dev` vulnerabilities.
   - Never attempt Windows Job-Object breakaway or WMI process creation in launcher scripts; always pass `CREATE_NO_WINDOW` (`0x08000000`) and `stdin=DEVNULL` on Windows subprocesses.

## 3. Bounded Agent Loop Protocol
1. Read `AGENTS.md`, `ARCHITECTURE.md`, and any active task delta (`TASK.md`) before modifying files.
2. Write or update unit and Hypothesis property-based tests first before changing production code.
3. Edit only files inside your assigned scope.
4. Run `python scripts/verify_all.py --scope <fast|backend|frontend|all> --compact` after edits.
5. **Circuit Breaker:** Maximum `3` automated fix attempts per task. On failure #3, stop, preserve the diff, and escalate to architecture review.

---

## 4. Zero-Laptop-Storage Architecture (< 500 MB Local) & Colab Workflow
- Keep this Windows workspace limited to source code, tests, configs, and lightweight CSV/JSON benchmark reports.
- **Never** download large model checkpoints (`bodhan-ai/indic-transcribe-core`, `ai4bharat/indictrans2-indic-indic-1B`, `bodhan-ai/indic-speak`) or full `ai4bharat/IndicVoices` shards to local Windows storage.
- On Colab, always configure `HF_HOME`, `HF_HUB_CACHE`, `HF_DATASETS_CACHE`, and `TORCH_HOME` under `/content/drive/MyDrive/BhashaSetu_S2S/hf_cache` **before** importing `huggingface_hub`, `transformers`, or `datasets`.
- Keep Google Drive for Desktop on Windows in **Stream files** mode and do not pin offline model directories.
- Never commit `.env` or paste raw `hf_...` tokens into source files or chat logs. Local runs read `HF_TOKEN` from `.env` or environment variables; Colab runs read `HF_TOKEN` from environment variables or `google.colab.userdata`.
- Before running remote Colab inference, verify the HF token account has accepted gated terms on `bodhan-ai/indic-transcribe-core`, `bodhan-ai/indic-speak`, `ai4bharat/indictrans2-indic-indic-1B`, and `ai4bharat/IndicVoices`.
- `ai4bharat/IndicVoices`: stream with `streaming=True`, split `valid` (not `test`), and audio column `audio_filepath` (not `audio`).
- `ai4bharat/indictrans2-indic-indic-1B`: use FLORES-200 script codes (e.g. `hin_Deva`, `tam_Taml`) with `IndicTransToolkit.IndicProcessor`.
- `bodhan-ai/indic-transcribe-core` and `bodhan-ai/indic-speak` both include an `inference.py` in their repository snapshots; load them via isolated module names so `sys.modules` never collides.
