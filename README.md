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
- **Consumer Web PWA + Offline Pack Inspector:** Built with Flutter 3.50 (`app_mobile_web`), responsive Mobile (`NavigationBar`) + Tablet/Desktop (`NavigationRail`) shell, light/dark themes matching official VaaniSetu branding, bundled 16 kHz demo voice clips, and 17 SHA-256 verified downloadable offline packs hosted on Hugging Face Hub CDN.
- **India DPDP Act 2023 & Security Hardening:** Ephemeral in-RAM audio processing (zero raw audio retention on server), opt-in text-only RL preference feedback (`POST /v1/feedback/preference`) with PII redaction (`scripts/export_rl_preferences.py`), WebSocket Origin/API-key/frame guards (`backend/security/guard.py`), and hardened CSP/HSTS headers.

---

## Quick Verification (Local)

```powershell
ruff check backend edge_export scripts tests
pytest -v

cd app_mobile_web
flutter analyze
flutter test
flutter build web --release
```

---

## Open-Source Credits & Licenses

Built with **Indic-Transcribe-core** and **Indic-Speak** from **Bodhan AI / AI4Bharat** (*Indic Open Model License v1.0*).
Also built with AI4Bharat **IndicTrans2**, **IndicConformer**, and **Cadence-Fast** (*MIT*), **IndicVoices / IN22-Conv** (*CC-BY-4.0*), Oomni **Mithi v1 Flash** (*Apache-2.0*), and **Silero VAD** (*MIT*). Commercial `CC-BY-NC-4.0` weights are strictly excluded.

See [LICENSE](LICENSE), [NOTICE](NOTICE), and [docs/LICENSE_MATRIX.md](docs/LICENSE_MATRIX.md).
