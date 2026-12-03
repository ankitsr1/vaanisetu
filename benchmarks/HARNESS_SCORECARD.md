# VaaniSetu Evaluation Harness Scorecard

- **Mode:** `local`
- **Generated (UTC):** `2026-12-03T14:03:49.170112+00:00`
- **Overall Result:** `PASS`
- **Total Duration:** `61015.83 ms`

| Gate | Check | Status | Duration | Summary |
| :--- | :--- | :--- | :--- | :--- |
| `gate_1` | Static Analysis, Pytest Zero-Warning & Source Footprint | **PASS** | 51956.3 ms | ruff=OK, pytest=125 passed (0 warnings), tracked=6.763 MB (240 files) |
| `gate_2` | Deterministic S2S E2E Streaming & Script Integrity | **PASS** | 195.6 ms | 4/4 S2S routes passed |
| `gate_3` | IP License Cleanliness, 17-Pack Parity & Demo WAV Integrity | **PASS** | 2.8 ms | parity=True, packs=17, nc_blocked=True, wavs=True |
| `gate_4` | Cybersecurity Hygiene, Manifest Hardening & Origin Guards | **PASS** | 1875.9 ms | secrets=0, android_cleartext_false=True, web_headers=True, evil_origin_403=True |
| `gate_5` | Dead-Link Audit & Anti-404 UI CTA Policy | **PASS** | 4159.0 ms | hf_sandbox_hidden=True, apk_cta=True, probed_urls=8, links_ok=True |
| `gate_6` | Scorecard & Audit Artifact Emission | **PASS** | 1.4 ms | Wrote harness_scorecard.json and HARNESS_SCORECARD.md |
| `gate_7` | Document AI OCR, Tables, PII Masking & Read-Aloud | **PASS** | 153.9 ms | pdf=200, tables=True, pii=True, xss_esc=True, spoof=415, speak_hz=24000 |
| `gate_8` | Blur Enhancer, Indian Checksums, Office Stage-0 & Scene Mode | **PASS** | 2630.2 ms | blur=True, checksums=True, math=True, html=True, scene=True |
