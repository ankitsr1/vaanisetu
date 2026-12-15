# VaaniSetu Security & India DPDP Compliance Architecture

**Product:** VaaniSetu Live Telephony Desk & Sovereign Enterprise Suite  
**Compliance Baselines:** India DPDP Act 2023 · RBI Recovery Guidelines 2027 · TRAI DND (09:00–21:00 IST) · OWASP Top 10 / LLM Top 10  

---

## Remediated Security & Privacy Controls (21 Controls Verified)

### Web, Edge & Client Privacy (Controls 1–7)
1. **Strict CSP & Security Headers (`web_platform/public/_headers`):** `script-src 'self'`, `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, COOP `same-origin`, COEP `credentialless`, HSTS `max-age=31536000`. Same-origin `AudioWorkletNode` (`/worklets/pstn-mic-worklet.js`) eliminates deprecated `ScriptProcessorNode` without `blob:` script relaxation.
2. **SSRF Proxy Protection (`deploy/cf_worker_gateway/src/index.js` & `backend/security/guard.py`):** Blocks private/metadata/loopback proxy bypasses (`169.254.169.254`, `10.0.0.0/8`, IPv4-mapped IPv6 `::ffff:`).
3. **URL PII Stripping — CWE-598 (`web_platform/src/pages/VoiceAgentsPage.tsx`):** Strips `?prefill_name=` and `?vertical=` query strings immediately on mount via `window.history.replaceState` after reading into volatile React state so names do not persist in browser history, analytics, or `Referer` logs.
4. **DPDP Phone Masking (`backend/agents/live_call_orchestrator.py` & `LiveTelephonyDesk.tsx`):** `mask_phone_dpdp()` masks displayed, logged, SSE-streamed, and print/PDF phone numbers to `+91 ••••••XXXX`.
5. **Zero-Disk Raw Audio & Document Retention:** All PCM16 waveforms, 8 kHz Plivo/Exotel media frames, and uploaded scans are processed purely in RAM and discarded on disconnect (`audio_bytes_persisted = 0`).
6. **CSV Formula Sanitization:** Campaign and reconciliation CSV exports sanitize leading `=`, `+`, `-`, `@` injection payloads.
7. **Zero Internal Model/Infra Disclosure (`backend/security/ip_stealth.py`, Gate 27):** All HTTP, WebSocket, and SSE JSON payloads pass through `sanitize_public_payload` & `sanitize_public_error`, stripping local hosts, tunnel domains, internal model weights, and file paths.

### Carrier Telephony & Real-Time Streaming Guards (Controls 8–14)
8. **Authenticated Plivo Webhook Verification (`backend/api/telephony_carrier_auth.py`):** Validates `X-Plivo-Signature-V3` HMAC-SHA256 signatures and trusted bearer keys cleanly.
9. **Webhook Replay Protection — CWE-294 (`telephony_carrier_auth.py`, `telephony_ws.py`):** Rejects stale timestamps exceeding `300 s` skew, caches nonces in a bounded `OrderedDict` LRU (`max=4096`), and deduplicates replayed `CallUUID` admissions (`max=2048`).
10. **HMAC-Scoped Live Transcript Authorization — CWE-639 (`backend/api/telephony_transfer.py`):** `/api/v1/telephony/calls/{call_id}/events` enforces constant-time HMAC-SHA256 `issue_call_transcript_token()` / `verify_call_transcript_token()` verification (`15 min` TTL, bound strictly to `call_id`).
11. **Live Call Transfer Toll-Fraud Prevention — CWE-20 (`backend/api/telephony_transfer.py`):** `build_safe_plivo_transfer_xml()` locks `<Dial><Number>` exclusively to server environment variable `VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER` validated against an Indian E.164 regex (`+91`), ignoring all client/LLM inputs.
12. **PIN + E.164 Allowlist Gating (`backend/api/telephony_ws.py`):** Outbound calls on `/api/v1/telephony/live-call` and `/demo-ring` require constant-time `X-Demo-Pin` verification (`min 8 chars`), strict `VAANISETU_DEMO_ALLOWED_NUMBERS` E.164 allowlisting, DND registry checks, and opt-out verification.
13. **Persistent SQLite WAL Rate Limiting — CWE-770 (`backend/storage/sqlite_store.py`):** `telephony_rate_limits` enforces `3 calls/hour` globally and per client IP across restarts, paired with `MAX_CONCURRENT_PSTN_CALLS = 10`.
14. **RBI 2027 & TRAI Quiet-Hour Compliance Guard:** Enforces `08:00–19:00 IST` (RBI recovery) and `09:00–21:00 IST` (TRAI standard) on unconsented outbound dialing while supporting 24×7 inbound (`+91 80 6434 2356`) and explicitly audited self-requested test callbacks.

### AI Orchestrator, Multimodal & Runtime Safeguards (Controls 15–26)
15. **OWASP LLM01 Prompt-Injection Guardrails (`backend/agents/live_call_orchestrator.py` & `backend/opd_api/clinical_safety_rules.py`):** Enforces bounded JSON schema (`answer | clarify | transfer_human | dnd_opt_out`), neutralizes visual prescription instruction overrides (`[redacted-directive]`), and locks `pharmacist_confirmed=False` on every initial extract (`/v1/opd/speak` returns `409 Conflict` until confirmed).
16. **Low-Confidence Noise Suppression (`voice_agents.py`, `telephony_ws.py`):** Ignores ASR frames below `0.35` confidence or `350 ms` VAD threshold so ambient noise cannot advance dialog state or degrade CSAT metrics.
17. **WebSocket & Upload Memory-DoS Bounds (`backend/security/guard.py` & `backend/opd_api/image_sanitizer.py`):** Caps JSON bodies (`1 MiB`), public OPD uploads (`10 MiB`, `20 MP`, `8,000 px` edge checked BEFORE pixel allocation to stop CWE-400 decompression bombs), WS binary frames (`256 KiB`), WS text frames (`64 KiB`), nesting depth (`8`), and per-IP active WebSockets (`4`).
18. **Polyglot & EXIF Metadata Stripping (`backend/opd_api/image_sanitizer.py`):** Validates strict JPEG/PNG/WebP/PDF magic bytes (CWE-434), clips trailing polyglot bytes, reconstructs clean pixel-only RGB buffers in RAM without EXIF/ICC/XMP metadata, and zeroizes raw upload buffers in `finally`.
19. **Scoped SHA-256 OPD API Keys, CIDR Allowlists & Atomic Credits (`backend/opd_api/auth_and_metering.py`):** Prefix-typed `vs_live_`/`vs_test_` keys stored strictly as SHA-256 digests with least-privilege scopes (`opd:extract`, `opd:batch`, `opd:confirm`, `opd:speak`, `catalog:read`), 90-day key rotation expiry, CIDR IP allowlisting, per-key monthly spend caps, atomic `BEGIN IMMEDIATE` credit reservation keyed by `Idempotency-Key` (CWE-362), and automatic refund on `422`/`5xx`.
20. **BOLA Tenant Isolation & SSRF-Safe Dual-Secret Webhooks (`backend/opd_api/auth_and_metering.py`):** Queries `batch_id` and `extract_id` strictly under `(tenant_id, id)` returning `404` across tenants (CWE-639); rejects private/loopback/metadata webhook URLs (CWE-918) and signs callbacks with rolling dual-secret `HMAC-SHA256` (`t=<ts>,v1=...,v2=...`, `300 s` replay window).
21. **Zero-PHI Compliance Audit & Anti-Scraping Guards (`backend/opd_api/auth_and_metering.py` & `backend/api/opd_public_api.py`):** Retains 180-day CERT-In / 365-day DPDP metadata-only audit events (`request_id`, `tenant_id`, `image_sha256`, `status_code`, `latency_ms` — zero patient names or drug lists), throttles bulk catalog scraping (`429 Retry-After`), and enforces per-tenant GPU concurrency caps.
22. **Zero AGPL & Commercial-Clean Weights:** Rejects copyleft/NC models cleanly in automated licensing gates.
23. **Non-Privileged Safe Subprocess Execution:** Zero `shell=True` invocations across runtime, scripts, and Windows launchers (`CREATE_NO_WINDOW`).
24. **OPD Clinical Safety, Schedule H1/X & LASA Isolation:** Disables `enable_auto_crop=False` unconditionally on OPD handwriting analysis, blocks cross-form LASA candidate suggestions, flags India Schedule H/H1/X & duplicate-salt/DDI advisories, and emits ABDM NRCeS FHIR R4 v6.5.0 (`SNOMED 440545006`) strictly as a pharmacist-in-the-loop co-pilot.
25. **CWE-1236 Formula-Safe Clinical Exports (`clinical_safety_rules.py` & `opdPrescription.ts`):** Escapes leading `=`, `+`, `-`, `@`, `\t`, and `\r` across Schedule H1 register CSV and OPD exports.
26. **28-Gate & 15-Gate Continuous Verification:** Every commit runs Ruff AST lint, zero-warning Pytest (`-W error`), TypeScript strict checks, ESLint (`--max-warnings 0`), Vitest, and the automated security/stealth harness.
