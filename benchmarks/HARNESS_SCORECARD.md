# VaaniSetu Evaluation Harness Scorecard

- **Mode:** `local`
- **Generated (UTC):** `2026-12-03T16:11:04.406645+00:00`
- **Overall Result:** `PASS`
- **Total Duration:** `34094.09 ms`

| Gate | Check | Status | Duration | Summary |
| :--- | :--- | :--- | :--- | :--- |
| `gate_1` | Static Analysis, Pytest Zero-Warning & Source Footprint | **PASS** | 27613.1 ms | ruff=OK, pytest=128 passed (0 warnings), tracked=6.893 MB (247 files) |
| `gate_2` | Deterministic S2S E2E Streaming & Script Integrity | **PASS** | 140.6 ms | 4/4 S2S routes passed |
| `gate_3` | IP License Cleanliness, 17-Pack Parity & Demo WAV Integrity | **PASS** | 2.1 ms | parity=True, packs=17, nc_blocked=True, wavs=True |
| `gate_4` | Cybersecurity Hygiene, Manifest Hardening & Origin Guards | **PASS** | 960.8 ms | secrets=0, android_cleartext_false=True, web_headers=True, evil_origin_403=True |
| `gate_5` | Dead-Link Audit & Anti-404 UI CTA Policy | **PASS** | 3566.2 ms | hf_sandbox_hidden=True, apk_cta=True, probed_urls=8, links_ok=True |
| `gate_6` | Scorecard & Audit Artifact Emission | **PASS** | 1.2 ms | Wrote harness_scorecard.json and HARNESS_SCORECARD.md |
| `gate_7` | Document AI OCR, Tables, PII Masking, Export, Q&A & Read-Aloud | **PASS** | 184.8 ms | pdf=200, tables=True, pii=True, xss_esc=True, spoof=415, speak_hz=24000, docx=True, qa=True |
| `gate_8` | Blur Enhancer, Indian Checksums, Office Stage-0 & Scene Mode | **PASS** | 1608.5 ms | blur=True, checksums=True, math=True, html=True, scene=True |
