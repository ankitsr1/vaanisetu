# VaaniSetu (वाणीसेतु · वाणीसेतुः) — 3-Tier Edge Architecture

> Architected by Ankit Srivastava · © 2026 Quantum Mind Network (`https://vaanisetu.pages.dev`)

## 1. Real Memory Budgets & Tier Selection

VaaniSetu never forces a 3.6 GB flagship stack onto a 4 GB phone. `HardwareRouter` ([hardware_router.py](file:///d:/Projects/Speechtospeech/backend/edge/hardware_router.py)) classifies devices into three tiers using live RAM, storage, battery, thermal state, target language, and network RTT telemetry:

| Tier | Eligibility | ASR | MT (CT2 INT8) | TTS | Total Pack |
| --- | --- | --- | --- | --- | --- |
| **Tier 1 (`FLAGSHIP_EDGE`)** | `total_ram >= 8.0 GB`, `free_ram >= 3.5 GB`, Flagship pack cached | `adidsh/indic-transcribe-core-int8-onnx` (or `Thunai-edge/indic-transcribe-core-int8`, 25 langs, auto-LID) | `indictrans2-indic-indic-dist-320M` + `en-indic-dist-200M` + `indic-en-dist-200M` (INT8) | `adidsh/indic-speak-int8-onnx` (`Q5_K_M` 2.23 GB GGUF + 79.8 MB INT8 ONNX Vocos) | ~3.6 GB (one-time) |
| **Tier 2 (`MIDRANGE_EDGE`)** | `total_ram >= 4.0 GB`, `free_ram >= 1.8 GB`, target in 11 major langs (`hi,en,bn,gu,kn,ml,mr,or,pa,ta,te`), Midrange pack cached | `NiranjanYadavIN/indicconformer-sherpa-onnx` (~188 MB/lang + shared `tokens.txt`) | `indictrans2-indic-indic-dist-320M` / `dist-200M` (CT2 INT8) | `Oomni/mithi-v1-flash` (`99.1M`, `197 MB`, Apache-2.0, `charvi`/`satvik`, 24 kHz CPU) | ~600–750 MB per language pair |
| **Tier 3 (`CLOUD_STREAMING`)** | `< 4.0 GB` RAM, thermal throttle, uncached pack, or low-resource 11 langs on `< 8 GB` phones | Local `Silero VAD` (`1.8 MB`) -> Cloud `WS /v1/s2s/stream` | Cloud `IsolatedIndicTrans2MT` | Cloud `IndicSpeakStreamingTTS` | < 5 MB local |

## 2. Mid-Session Failover State Machine
1. Sessions start in the highest healthy tier (`Tier 1`, `Tier 2`, or `Tier 3` Cloud WS).
2. If online streaming experiences `network_rtt_ms > 450 ms` or WebSocket disconnect while a compatible Tier 1 or Tier 2 pack is cached, `HardwareRouter.select_tier(...)` sets `failover_active=True` and executes the next utterance completely offline without dropping user context or re-prompting for an input language.
3. On thermal throttling (`thermal_throttled=True`) or critical battery (`battery_percent < 12%`) while online, Tier 1/2 offloads inference back to `CLOUD_STREAMING` to avoid OS OOM kills.

## 3. Tier 1 `llama.cpp` + INT8 Vocos Binding Contract
On ARM64 Android/iOS (`Tier 1`), `adidsh/indic-speak-int8-onnx` runs as a two-stage graph:
1. **`llama.cpp` GGUF (`gguf/indic-speak-q5_k_m.gguf`, 2.23 GiB):** Prompt formatted as `<|start_of_human|><|begin_of_text|><|speaker>{speaker}<speaker|>\n{text}<|eot_id|><|end_of_human|><|start_of_ai|><|start_of_speech|>` emits 7-codebook SNAC tokens per acoustic frame (`<|snac_0|>` base offset + `4096 * codebook_idx`) until `<|end_of_speech|>`.
2. **SNAC Quantizer (`from_codes`) + INT8 ONNX Vocos (`onnx/vocos_backbone_int8.onnx`, 79.8 MiB):** Converts hierarchical SNAC codes `(c0, c1, c2)` to latent `z_q [1, 768, L]`, then ONNX Runtime CPU decodes `z_q -> 24 kHz mono float32 waveform` cleanly at sub-0.05× RTF on CPU.
