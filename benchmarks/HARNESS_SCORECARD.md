# VaaniSetu Evaluation Harness Scorecard

- **Mode:** `local`
- **Generated (UTC):** `2026-12-03T10:23:14.700067+00:00`
- **Overall Result:** `PASS`
- **Total Duration:** `45789.81 ms`

| Gate | Check | Status | Duration | Summary |
| :--- | :--- | :--- | :--- | :--- |
| `gate_1` | Static Analysis, Pytest Zero-Warning & Source Footprint | **PASS** | 40740.3 ms | ruff=OK, pytest=108 passed (0 warnings), tracked=6.515 MB (226 files) |
| `gate_2` | Deterministic S2S E2E Streaming & Script Integrity | **PASS** | 189.1 ms | 4/4 S2S routes passed |
| `gate_3` | IP License Cleanliness, 17-Pack Parity & Demo WAV Integrity | **PASS** | 2.7 ms | parity=True, packs=17, nc_blocked=True, wavs=True |
| `gate_4` | Cybersecurity Hygiene, Manifest Hardening & Origin Guards | **PASS** | 1888.8 ms | secrets=0, android_cleartext_false=True, web_headers=True, evil_origin_403=True |
| `gate_5` | Dead-Link Audit & Anti-404 UI CTA Policy | **PASS** | 2965.9 ms | hf_sandbox_hidden=True, apk_cta=True, probed_urls=8, links_ok=True |
| `gate_6` | Scorecard & Audit Artifact Emission | **PASS** | 2.7 ms | Wrote harness_scorecard.json and HARNESS_SCORECARD.md |
