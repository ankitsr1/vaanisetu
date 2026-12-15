# VaaniSetu (वाणीसेतु · वाणीसेतुः)

> **Speak Any Indian Language. Hear Your Own.**
> Real-time and offline speech-to-speech voice translation across **22 scheduled Indian languages + Indian English (23 total)** — no login required.

- **Live Web PWA:** https://vaanisetu.pages.dev
- **Legal Owner & Organization:** [Quantum Mind Network](https://www.quantummindnetwork.com)
- **Principal Architect & Author:** Ankit Srivastava (`ankit.srivastava@quantummindnetwork.com`)
- **Copyright:** © 2026 Quantum Mind Network

---

## Core Capabilities

- **Zero-Friction Auto Language Detection:** Pick only the output language or Indian hometown (city, district, or PIN prefix across all 23 supported languages); incoming speech is auto-detected.
- **3-Tier Hybrid Architecture (`backend/edge/hardware_router.py`):**
  - **Tier 1 Flagship Edge (`>= 8 GB RAM`):** `Indic-Transcribe-core` INT8 ONNX + `CTranslate2 INT8` IndicTrans2 + `Indic-Speak` Q5_K_M GGUF / Vocos INT8 across all 22 languages offline.
  - **Tier 2 Mid-Range Edge (`>= 4 GB RAM`):** Per-language `sherpa-onnx` IndicConformer INT8 + CTranslate2 INT8 + `Mithi v1 Flash` (Apache-2.0) 11 major languages.
  - **Tier 3 Cloud Streaming:** Sub-2s streaming WebSocket pipeline (`/v1/s2s/stream`) with token-level SNAC TTS streaming and instant voice barge-in.
- **Consumer Flagship Web Platform (`web_platform/`) & Offline-First Mobile App (`app_mobile_web/`):** Native 12-route multi-page responsive web platform (Desktop, Laptop, Tablet & Mobile) built with React 19 + TypeScript + Tailwind CSS + Framer Motion + Three.js (`web_platform`)—including a **4-Task Home Quick Launcher**, **VaaniSetu Live Telephony Desk** (live Plivo `+91 80 6434 2356` bidirectional carrier streaming + instant Web Audio calls with autonomous KB/LLM query solving, `<Dial>` human transfer & HMAC-scoped SSE transcripts), **Smart AI Frame™ (`/products/smart-frame`)** (`Q-Translate AI™`, `Q-Vision AI™`, `Q-AR Nexus™` interactive pillar tabs inside a **3D Animated Smart Eyeglasses Frame HUD** with full 22-language output localization), **Enterprise Voice Suite**, **Multi-Speaker QR Bridge Rooms**, and Cloudflare Pages Per-Route Edge SEO (`_middleware.js`)—talking to our 100% own-model FastAPI backend (`POST /v1/s2s/translate-audio`, `/v1/documents/*`, `/v1/documents/eci-roll-extract`, `/api/v1/agents/*`, `/api/v1/telephony/live-call`, `/api/v1/studio/*`, `/api/v1/rooms/*`, `/api/v1/smart-frame/*`, `/api/v1/user/speech-preferences`), `11`-tool `vaanisetu-mcp`, SQLite WAL persistence, and `28`-gate autonomous evaluation harness, paired with the `v2.2.0` Flutter Android/iOS mobile app (`app_mobile_web`) featuring 17 SHA-256 verified downloadable offline packs hosted on Hugging Face Hub CDN.
- **5-Pillar Sovereign Document, ID & Picture AI:** End-to-end **Parse, Extract, Classify, Split & Batch-Translate** workbench across PDFs, images/scans, IDs (`Aadhaar`/`PAN`/`GSTIN` checksums before DPDP masking), Office docs (`.docx`/`.xlsx`/`.pptx`/`.html`/`.json`), multi-page electoral rolls (`/v1/documents/reconcile-batch` & `/v1/documents/eci-roll-extract`), and `.zip` bundles—combining zero-GPU Stage 0 extraction with `Vaani-Verify™` KrutiDev/blank/loop gating, closed-loop Tier-2 high-res tile recovery, Stage 0.5 adaptive blur/glare restoration, Stage 2 RapidOCR + confidence-gated VLM (`_should_invoke_vlm` / `VAANISETU_VLM_MODE`), and 24 kHz Voice Read-Aloud across all 23 supported languages.
- **Windows One-Click Local RTX GPU Lifecycle:** `start_vaanisetu_gpu.bat`, `stop_vaanisetu_gpu.bat`, and `restart_vaanisetu_gpu.bat` launch local Ollama (`glm-ocr:q8_0`), the 8 GB RTX FastAPI server, and Cloudflare Quick Tunnel auto-publishing `/runtime-config.json` to Cloudflare KV (`0 B` persistent audio/document retention).
- **India DPDP Act 2023 & Security Hardening (`docs/SECURITY.md`):** 26 verified security/privacy controls including ephemeral in-RAM audio/document processing (`0 B` persistent retention), DPDP phone masking (`+91 ••••••XXXX`), URL PII stripping, HMAC-signed live transcript tokens, server-locked Plivo `<Dial>` transfer anti-toll-fraud guards, metered third-party OPD API (`/v1/opd/extract`, `/batch`, `/confirm`, `/speak` 409 lock, ABDM FHIR R4 v6.5.0, Schedule H/H1/X & DDI locks) with scoped SHA-256 keys, atomic `BEGIN IMMEDIATE` idempotency, pixel-bomb/polyglot sanitization, SSRF webhook blocking, 180-day zero-PHI compliance logs, and hardened CSP/HSTS headers.

---

## Quick Verification (Local)

```powershell
python -m ruff check backend scripts tests harness edge_export
python -m pytest -W error -q
python -m harness.vaanisetu_eval_harness --mode local --check-links
npm --prefix web_platform run lint
npm --prefix web_platform run build
node --check packages/vaanisetu-mcp/src/server.mjs
```

---

## Open-Source Credits & Licenses

Built with **Indic-Transcribe-core** and **Indic-Speak** from **Bodhan AI / AI4Bharat** (*Indic Open Model License v1.0*).
Also built with AI4Bharat **IndicTrans2**, **IndicConformer**, and **Cadence-Fast** (*MIT*), **IndicVoices / IN22-Conv** (*CC-BY-4.0*), Oomni **Mithi v1 Flash** (*Apache-2.0*), and **Silero VAD** (*MIT*). Commercial `CC-BY-NC-4.0` weights are strictly excluded.

See [LICENSE](LICENSE), [NOTICE](NOTICE), and [docs/LICENSE_MATRIX.md](docs/LICENSE_MATRIX.md).
