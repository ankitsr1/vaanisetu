# VaaniSetu Evaluation Harness Scorecard

- **Mode:** `local`
- **Generated (UTC):** `2026-12-03T12:21:59.965336+00:00`
- **Overall Result:** `PASS`
- **Total Duration:** `25622.98 ms`

| Gate | Check | Status | Duration | Summary |
| :--- | :--- | :--- | :--- | :--- |
| `gate_1` | Static Analysis, Pytest Zero-Warning & Source Footprint | **PASS** | 21203.7 ms | ruff=OK, pytest=120 passed (0 warnings), tracked=6.704 MB (241 files) |
| `gate_2` | Deterministic S2S E2E Streaming & Script Integrity | **PASS** | 132.2 ms | 4/4 S2S routes passed |
| `gate_3` | IP License Cleanliness, 17-Pack Parity & Demo WAV Integrity | **PASS** | 1.9 ms | parity=True, packs=17, nc_blocked=True, wavs=True |
| `gate_4` | Cybersecurity Hygiene, Manifest Hardening & Origin Guards | **PASS** | 1096.5 ms | secrets=0, android_cleartext_false=True, web_headers=True, evil_origin_403=True |
| `gate_5` | Dead-Link Audit & Anti-404 UI CTA Policy | **PASS** | 3063.3 ms | hf_sandbox_hidden=True, apk_cta=True, probed_urls=8, links_ok=True |
| `gate_6` | Scorecard & Audit Artifact Emission | **PASS** | 0.9 ms | Wrote harness_scorecard.json and HARNESS_SCORECARD.md |
| `gate_7` | Document AI OCR, Tables, PII Masking & Read-Aloud | **PASS** | 124.3 ms | pdf=200, tables=True, pii=True, xss_esc=True, spoof=415, speak_hz=24000 |
