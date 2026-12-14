# TASK.md — Phase 55 Active Ledger

## Goal
Ship **VaaniSetu Live Telephony Desk** replacing VC/Simulator branding with live Plivo `+91 80 6434 2356` bidirectional streaming, autonomous KB/LLM query solving, automatic `<Dial>` human transfer, signed live transcript SSE, 7 cybersecurity/DPDP fixes, full-site Playwright audit, and model benchmark harness.

## Milestones
- [x] Gate 1 Recon: audited Plivo captures, webhook replay paths, Gate 27 `prefill_name` invariant, and CWE gaps
- [x] V1 Core: `sqlite_store.py` WAL telephony rate limit, `telephony_carrier_auth.py` replay skew guard, `live_call_orchestrator.py`, `telephony_transfer.py`
- [x] V2 API: upgraded `telephony_ws.py` (`/live-call`, `/calls/{id}/events`, `/calls/recent`, `/plivo/transfer-xml`, `MAX_CONCURRENT_PSTN_CALLS=10`, low-confidence suppression) & `voice_agents.py`
- [x] V3/V4 Web UI: renamed to `LiveTelephonyDesk.tsx`, dual-mode Plivo/Browser desk, DPDP `+91 ••••••XXXX` masking, URL `history.replaceState` PII stripping, separate latency cards, print header & compliance card wrapping fixes
- [x] V5 QA & Docs: `test_phase55_live_telephony_and_security.py`, `benchmark_all_models.py`, `audit_full_website.py`, `docs/SECURITY.md`, `README.md`, `ARCHITECTURE.md`
- [ ] Deploy & CI: 15/15 `verify_all.py`, Cloudflare Pages deploy, full-site Playwright live verification, commit/push `main`, green GitHub Actions CI
