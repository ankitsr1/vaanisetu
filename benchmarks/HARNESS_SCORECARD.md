# VaaniSetu Evaluation Harness Scorecard

- **Mode:** `local`
- **Generated (UTC):** `2026-12-04T08:17:43.721625+00:00`
- **Overall Result:** `PASS`
- **Total Duration:** `24669.32 ms`

| Gate | Check | Status | Duration | Summary |
| :--- | :--- | :--- | :--- | :--- |
| `gate_1` | Static Analysis, Pytest Zero-Warning & Source Footprint | **PASS** | 451.8 ms | ruff=OK, pytest=SKIPPED, tracked=7.239 MB (260 files) |
| `gate_2` | Deterministic S2S E2E Streaming & Script Integrity | **PASS** | 300.7 ms | 4/4 S2S routes passed |
| `gate_3` | IP License Cleanliness, 17-Pack Parity & Demo WAV Integrity | **PASS** | 3.0 ms | parity=True, packs=17, nc_blocked=True, wavs=True |
| `gate_4` | Cybersecurity Hygiene, Manifest Hardening & Origin Guards | **PASS** | 2311.1 ms | secrets=0, android_cleartext_false=True, web_headers=True, evil_origin_403=True |
| `gate_5` | Dead-Link Audit & Anti-404 UI CTA Policy | **PASS** | 3033.6 ms | hf_sandbox_hidden=True, apk_cta=True, probed_urls=8, links_ok=True |
| `gate_6` | Scorecard & Audit Artifact Emission | **PASS** | 1.3 ms | Wrote harness_scorecard.json and HARNESS_SCORECARD.md |
| `gate_7` | Document AI OCR, Tables, PII Masking, Export, Q&A & Read-Aloud | **PASS** | 684.9 ms | pdf=200, tables=True, pii=True, xss_esc=True, spoof=415, speak_hz=24000, docx=True, qa=True |
| `gate_8` | Blur Enhancer, Indian Checksums, Office Stage-0 & Scene Mode | **PASS** | 16733.8 ms | blur=True, checksums=True, math=True, html=True, scene=True |
| `gate_9` | Interactive BBoxes, Voice-Note S2S, Android OS Intents & vaanisetu-mcp | **PASS** | 333.4 ms | index=True, bboxes=True, previews=True, audio=True, spoof415=True, mcp=True, android=True |
| `gate_10` | 5-Pillar Doc AI, XLSX Export, 7-Tool MCP & Paused Mobile CI | **PASS** | 628.5 ms | extract=True, null_absent=True, classify=True, split=True, batch_tx=True, xlsx=True, mcp7=True, mobile_paused=True |
