# BhashaSetu S2S — Workspace Agent Instructions

## 1. Zero-Laptop-Storage Architecture (< 500 MB Local)
- Keep this Windows workspace (`d:\Projects\Speechtospeech`) limited to source code, tests, configs, and lightweight CSV benchmark reports.
- **Never** download model checkpoints (`bodhan-ai/indic-transcribe-core`, `ai4bharat/indictrans2-indic-indic-1B`, `bodhan-ai/indic-speak`) or full `ai4bharat/IndicVoices` shards to local Windows storage.
- On Colab, always configure `HF_HOME`, `HF_HUB_CACHE`, `HF_DATASETS_CACHE`, and `TORCH_HOME` under `/content/drive/MyDrive/BhashaSetu_S2S/hf_cache` **before** importing `huggingface_hub`, `transformers`, or `datasets`.
- Keep Google Drive for Desktop on Windows in **Stream files** mode and do not pin `BhashaSetu_S2S` for offline sync.

## 2. Credentials & Gated Access
- Never commit `.env` or paste raw `hf_...` tokens into source files or chat logs.
- Local runs read `HF_TOKEN` from `.env` or environment variables; Colab runs read `HF_TOKEN` from environment variables or `google.colab.userdata`.
- Before running remote inference, verify that the Hugging Face account owning `HF_TOKEN` has accepted the gated terms on:
  - `bodhan-ai/indic-transcribe-core`
  - `bodhan-ai/indic-speak`
  - `ai4bharat/indictrans2-indic-indic-1B`
  - `ai4bharat/IndicVoices`

## 3. Google Colab Execution Paths
- **Interactive / MCP (`colab-proxy-mcp`):** Configured in `~/.gemini/config/mcp_config.json` via `uvx git+https://github.com/googlecolab/colab-mcp`. Pair with an open Colab notebook runtime in the browser.
- **CLI Batch (`google-colab-cli`):** Run inside WSL2 Ubuntu (native Windows lacks `termios` support). Authenticate via `colab auth` / `colab init-gcp-project`, provision with `colab new --gpu L4`, mount Drive with `colab drivemount`, execute with `colab exec`, download small CSV artifacts with `colab download`, and **always** run `colab stop` immediately afterward.

## 4. Model & Dataset Contracts
- `ai4bharat/IndicVoices`: stream with `streaming=True`, split `valid` (not `test`), and audio column `audio_filepath` (not `audio`).
- `ai4bharat/indictrans2-indic-indic-1B`: use FLORES-200 script codes (e.g. `hin_Deva`, `tam_Taml`) with `IndicTransToolkit.IndicProcessor`.
- `bodhan-ai/indic-transcribe-core` and `bodhan-ai/indic-speak` both include an `inference.py` in their repository snapshots; load them via isolated module names so `sys.modules` never collides.

## 5. Local Verification Gate
- Run `ruff check scripts tests` and `pytest -q` before dispatching code to Colab.
