---
title: VaaniSetu Live S2S
emoji: 🌉
colorFrom: indigo
colorTo: yellow
sdk: gradio
sdk_version: 5.12.0
app_file: app.py
suggested_hardware: zero-a10g
license: apache-2.0
pinned: true
short_description: Real-time 22-language Indian speech-to-speech translator by Quantum Mind Network
---

# VaaniSetu (`वाणीसेतु · वाणीसेतुः`) — Live ZeroGPU Sandbox

> **Speak Any Indian Language. Hear Your Own.**  
> Official 24/7 Public GPU Sandbox for [https://vaanisetu.pages.dev](https://vaanisetu.pages.dev) · © 2026 **Quantum Mind Network** ([quantummindnetwork.com](https://www.quantummindnetwork.com)) · Principal Architect: **Ankit Srivastava** (`ankit.srivastava@quantummindnetwork.com`).

## Architecture Running in This Space
- **VAD + Auto-LID + ASR:** `snakers4/silero-vad` (MIT) + `bodhan-ai/indic-transcribe-core` (Indic Open Model License v1.0) across all 22 scheduled Indian languages + English
- **Direct 22×22 + English MT:** CTranslate2 INT8 (`ai4bharat/indictrans2-indic-indic-dist-320M`, `en-indic-dist-200M`, `indic-en-dist-200M` — MIT License)
- **Fast Neural Voice Output:** `Oomni/mithi-v1-flash` (`197 MB`, Apache-2.0, `24 kHz` Charvi & Satvik voices across 11 major Indian languages, with native-script text translation for all 22+ languages)
- **Zero-Retention DPDP Act 2023 Safeguard:** Spoken audio stays strictly ephemeral in memory and is discarded immediately after each turn.
