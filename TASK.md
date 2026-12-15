# TASK.md — Phase 58 Active Ledger

## Goal
Ship **VaaniSetu Metered Third-Party OPD Prescription API (`/v1/opd/*`)**, **ABDM NRCeS FHIR R4 v6.5.0** export, **India Schedule H / H1 / X + DDI safety rules**, **16-Vector Zero-Trust Security Hardening**, **3-Step Ink-to-Card Workbench & Pricing UI**, and the **1-Page Commercial Sales Sheet PDF**.

## Milestones
- [x] Gate 1 Recon: audited existing OPD endpoints, `ws_stream.py` (<420 lines), `BodySizeLimitMiddleware`, and `OpdPrescriptionPage.tsx` contracts
- [x] V1 Core (`backend/opd_api/`): `auth_and_metering.py` (SHA-256 scoped keys, CIDR allowlists, atomic `BEGIN IMMEDIATE` credit reservation & auto-refund, BOLA-isolated batch jobs, 180-day zero-PHI compliance logs, GST SAC 998314 summary, SSRF-safe dual-secret webhooks), `image_sanitizer.py` (`<=10 MiB` / `<=20 MP` / `<=8000 px`, EXIF/polyglot strip, RAM zeroization), `clinical_safety_rules.py` (Schedule H/H1/X, O(n) DDI/duplicate salt, OWASP LLM01 sanitization, `[x1,y1,x2,y2]` bbox alignment, CWE-1236 CSV, opt-in PII-masked crop), `abdm_fhir_mapper.py` (SNOMED `440545006` + LOINC vitals)
- [x] V2 API: `backend/api/opd_public_api.py` (`/v1/opd/extract`, `/batch`, `/batch/{id}`, `/confirm`, `/speak` 409 lock, `/catalog/search`, `/pricing`, `/billing/summary`), wired cleanly into `ws_stream.py` (<420 lines), `ws_session.py`, `document_ai.py`, and `cf_worker_gateway/src/index.js`
- [x] V3/V4 Web UI & Commercial PDF: 3-step stepper, Ink-to-Card spotlight, ABDM FHIR R4 & Schedule H1 CSV exports on `OpdPrescriptionPage.tsx`, `OPD Rx API + FHIR R4` quickstart in `SdkQuickstart.tsx`, interactive 4-tier OPD API estimator on `DevelopersPage.tsx` and `PricingPage.tsx`, plus 1-page A4 `docs/VaaniSetu_OPD_API_Sales_Sheet.pdf`
- [x] V5 QA & Docs: `tests/test_phase58_opd_api_security.py`, Vitest coverage in `platform.test.tsx`, `docs/SECURITY.md`, `README.md`, `ARCHITECTURE.md`
- [x] Deploy & CI: 15/15 `verify_all.py`, Cloudflare Pages deploy, full-site Playwright live verification, commit/push `main`, green GitHub Actions CI
