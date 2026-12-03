# VaaniSetu (वाणीसेतु · वाणीसेतुः) — License & Governance Matrix

> © 2026 Quantum Mind Network (`https://www.quantummindnetwork.com`) · Principal Architect: Ankit Srivastava (`ankit.srivastava@quantummindnetwork.com`) · https://vaanisetu.pages.dev

## 1. Automated License Policy
- **Permitted for Commercial Self-Hosted / Edge On-Device Product:** `MIT`, `Apache-2.0`, `BSD-3-Clause`, `CC-BY-4.0`, `Indic Open Model License v1.0` (with required attribution and hosted-API boundary compliance).
- **Hard-Blocked:** `CC-BY-NC-4.0` (and any non-commercial `*-NC*` license). Checked programmatically via `backend.pipeline.interfaces.validate_model_license(...)` and `edge_export.build_pack_manifest` so non-commercial checkpoints never enter Cloud endpoints or downloadable Edge packs.

## 2. Cloud & Edge Model Checkpoints (Phase 2 + Phase 3)

| Role | Checkpoint / Pack Component | License | Commercial Product | Third-Party Hosted API | Edge Tier / Distribution Notes |
| --- | --- | --- | --- | --- | --- |
| **VAD / Endpointing** | `snakers4/silero-vad` | `MIT` | Allowed | Allowed | Local 1.8 MB ONNX on all tiers. |
| **Cloud Primary ASR** | `bodhan-ai/indic-transcribe-core` | `Indic Open Model License v1.0` | Allowed | Requires Bodhan AI approval | Requires Bodhan attribution; based on `nvidia/canary-1b-v2` (CC-BY-4.0). |
| **Tier 1 Edge ASR (ONNX INT8)** | `adidsh/indic-transcribe-core-int8-onnx` / `Thunai-edge/indic-transcribe-core-int8` | `Indic Open Model License v1.0` | Allowed (on-device end-user execution) | Requires Bodhan AI approval | Community INT8 ONNX derivatives of `bodhan-ai/indic-transcribe-core`. Must retain `LICENSE`, `NOTICE.md`, and `"Built with Indic-Transcribe-core from Bodhan AI / AI4Bharat"`. |
| **Tier 2 Edge ASR (Per-Lang CTC)** | `NiranjanYadavIN/indicconformer-sherpa-onnx` | `MIT` (Indic languages) / `CC-BY-4.0` (`en` NeMo FastConformer) | Allowed | Allowed | Repo card carries Apache-2.0 wrapper; 22 Indian language CTC models (`<lang>/model.int8.onnx` + `tokens.txt`) inherit AI4Bharat IndicConformer MIT terms; `en/` uses NeMo CTC (CC-BY-4.0). |
| **Punctuation Restoration** | `ai4bharat/Cadence-Fast` | `MIT` | Allowed | Allowed | Used between unpunctuated CTC ASR (`IndicConformer`) and MT. |
| **Cloud & Edge MT (`22x22` & `En<->Indic`)** | `ai4bharat/indictrans2-indic-indic-1B`, `indictrans2-indic-indic-dist-320M`, `indictrans2-en-indic-dist-200M`, `indictrans2-indic-en-dist-200M` | `MIT` | Allowed | Allowed | Full commercial & API freedom via MIT; CTranslate2 INT8 packs exported strictly from official AI4Bharat MIT weights. |
| **Cloud Primary TTS** | `bodhan-ai/indic-speak` | `Indic Open Model License v1.0` | Allowed (self-hosted) | Requires Bodhan AI approval | `13 Production` + `10 Preview` voices. |
| **Tier 1 Edge TTS (Q5_K_M GGUF + Vocos INT8)** | `adidsh/indic-speak-int8-onnx` | `Indic Open Model License v1.0` | Allowed (on-device end-user execution) | Requires Bodhan AI approval | Pairs `indic-speak-q5_k_m.gguf` (2.23 GB) + `vocos_backbone_int8.onnx` (79.8 MB). Retain `Built with Indic-Speak from Bodhan AI / AI4Bharat`. |
| **Audio Codec Quantizer** | `hubertsiuzdak/snac_24khz` | `MIT` | Allowed | Allowed | SNAC quantizer used with `indic-speak`. |
| **Tier 2 Edge TTS (11 Major Langs)** | `Oomni/mithi-v1-flash` | `Apache-2.0` | Allowed | Allowed | `99.1M`, `197 MB`, 24 kHz CPU (`charvi` / `satvik`), zero API restriction. Built on Maya2-native + Kokoro (Apache-2.0). |
| **Fallback Apache-2.0 TTS** | `ai4bharat/indic-parler-tts` | `Apache-2.0` | Allowed | Allowed | Fallback for unrestricted public third-party TTS APIs. |
| **Future Low-Resource Edge Recipe Data** | `ai4bharat/indicvoices_r` | `CC-BY-4.0` | Allowed | Allowed | Used for distilled VITS-ONNX recipe; Meta MMS (`CC-BY-NC-4.0`) is strictly excluded. |
| **Non-Commercial Checkpoints (e.g. Meta MMS)** | Any `CC-BY-NC-4.0` weights | `CC-BY-NC-4.0` | **Blocked** | **Blocked** | Programmatically rejected by `validate_model_license(...)`. |

## 3. Attribution Obligations
- **Bodhan AI Models & Edge Derivatives (`indic-transcribe-core`, `indic-speak`, `indic-transcribe-core-int8-onnx`, `Thunai-edge/indic-transcribe-core-int8`, `indic-speak-int8-onnx`):** Preserve upstream `LICENSE` / `NOTICE.md` files inside downloaded bundles and surface `"Built with Indic-Transcribe-core and Indic-Speak from Bodhan AI / AI4Bharat"` in app About/Attributions.
- **Mithi v1 Flash (`Oomni/mithi-v1-flash`):** Retain Apache-2.0 `LICENSE` and upstream credits for Maya2-native and Kokoro.
- **IndicTrans2 & IndicConformer:** Retain MIT / CC-BY-4.0 credits for AI4Bharat and NVIDIA NeMo.
