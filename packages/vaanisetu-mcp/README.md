# vaanisetu-mcp

Zero-dependency Model Context Protocol (MCP) server & CLI (`Node.js >= 18`) for **VaaniSetu (BhashaSetu S2S)** across all 22 scheduled Indian languages.

## Features
- **Zero third-party npm dependencies** (`node:fs`, `node:path`, `node:readline`, native `fetch`, `FormData`, `Blob`).
- Exposes 11 MCP tools via stdio JSON-RPC 2.0:
  1. `vaanisetu_resolve_hometown` — map any city/district/hometown (`Varanasi`, `Coimbatore`, `Guwahati`) to language code, FLORES-200 script, and recommended speaker.
  2. `vaanisetu_translate_audio` — upload `.wav`/`.ogg`/`.mp3`/`.m4a`/`.webm` voice notes in RAM (`0` bytes on disk) to `POST /v1/s2s/translate-audio`.
  3. `vaanisetu_process_document` — extract Markdown, Page-First relevance index, DPDP-masked text/tables, normalized `[x0, y0, x1, y1]` bounding boxes, and Indian language translation via `POST /v1/documents/process`.
  4. `vaanisetu_ask_document` — multilingual voice/text Q&A grounded on extracted document text via `POST /v1/documents/qa`.
  5. `vaanisetu_pack_catalog` — inspect offline downloadable INT8/ONNX model packs via `GET /v1/edge/packs`.
  6. `vaanisetu_classify_document` — classify uploaded documents strictly in RAM into custom `{type, description}` categories with confidence score and reasoning via `POST /v1/documents/classify`.
  7. `vaanisetu_split_document` — split multi-page PDF or ZIP document bundles strictly in RAM into contiguous typed page segments via `POST /v1/documents/split`.
  8. `vaanisetu_list_agents` — list all own-model VaaniSetu Voice Agents, node counts, and TRAI readiness via `GET /api/v1/agents`.
  9. `vaanisetu_auto_build_agent` — generate and validate a multi-node Voice Agent graph + TRAI guardrails via `POST /api/v1/agents/auto-build`.
  10. `vaanisetu_speech_preferences` — read or persist cross-platform user speech preferences via `/api/v1/user/speech-preferences`.
  11. `vaanisetu_analyze_ar_frame` — analyze a Smart AI Frame camera image strictly in RAM (`0 B` disk) via `POST /api/v1/smart-frame/analyze-frame`, returning Apache-2.0 object detections, DPDP-masked signage anchors, 22-language translations, spatial cues, and `AR_COG_SYNC_LOG` telemetry.

## Environment Variables
- `VAANISETU_API_URL` (default: `http://127.0.0.1:8000`)
- `VAANISETU_API_KEY` (optional; sent as `X-API-Key` when configured)

## Quick Start

```bash
# Inspect tools & schema
npx vaanisetu-mcp --list-tools

# Check live backend health
npx vaanisetu-mcp --health

# Run demo probe against backend
npx vaanisetu-mcp --demo
```

## Antigravity / Cursor / Claude Desktop `mcp_config.json`

```json
{
  "mcpServers": {
    "vaanisetu": {
      "command": "node",
      "args": ["./packages/vaanisetu-mcp/bin/vaanisetu-mcp.mjs"],
      "env": {
        "VAANISETU_API_URL": "http://127.0.0.1:8000"
      }
    }
  }
}
```
