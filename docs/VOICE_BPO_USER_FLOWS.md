# VaaniSetu Voice BPO — Complete User Stories, Architecture & End-to-End Call Flows

**Scope:** `/products/voice-agents` (**VaaniSetu Live Telephony Desk**)  
**Modes Supported:** `Live Phone (+91 Plivo PSTN · 8 kHz μ-law / PCM)` and `Instant Browser Call (Web Audio · 8 kHz PSTN / 24 kHz HD)`  
**Privacy & Storage Guarantees:** `0 bytes` raw audio persisted on disk; all caller numbers DPDP-masked (`+91 ••••••XXXX`).

---

## 1. Complete Product User Stories & Acceptance Criteria

### US-1 — Outbound PIN-Gated Live Phone Call (`+91 Plivo`)
- **As a** BFSI / Hospital / E-Commerce operator or founder running a live call test,
- **I want** to choose my industry agent (`BFSI RBI-2027 Recovery`, `E-Commerce 2-Hr COD/NDR`, or `Hospital / Clinic Appointment & Rx Desk`), enter `X-Demo-Pin` (synced hot via `get_runtime_env()` with `.env` line 30), select my pre-verified `+91` mobile, and click **Call Phone Now**,
- **So that** Plivo dials from `+91 80 6434 2356` passing `agent_id` cleanly into `/plivo/answer`, streams `8 kHz` audio seamlessly, and displays the real-time transcript and call outcome in the browser.
- **Acceptance Criteria:**
  1. Given valid `X-Demo-Pin` + allowlisted number + consent, `POST /api/v1/telephony/live-call` returns `{ status: "ringing", call_id, masked_to, transcript_token }` and attaches live SSE + polling fallback.
  2. Given an invalid/missing PIN or unallowlisted number, the server rejects fail-closed with HTTP `403`.
  3. Plivo's `answer_url` carries `&agent_id=<selected>` so calling the Hospital desk runs `agent_hospital_opd`, not the BFSI fallback.

### US-2 — 24x7 Inbound Customer Call (`+91 80 6434 2356`) & Stream Sync
- **As a** customer dialing `+91 80 6434 2356` from any phone at any hour,
- **I want** immediate human-like voice reception in my Indian language without night-window inbound blocks,
- **So that** my query is resolved directly, and supervisors can click **Sync Inbound Stream** (`GET /api/v1/telephony/calls/recent`) to watch live turns and telemetry on screen.
- **Acceptance Criteria:**
  1. Inbound webhook `/api/v1/telephony/plivo/answer` validates Plivo V3 HMAC + nonce + `300 s` skew window and opens `<Stream bidirectional="true" keepCallAlive="true">`.
  2. Call metadata transitions cleanly through `ringing` -> `connected` -> `completed` / `escalated_to_human` / `dnd_opted_out`.

### US-3 — Natural Voice Clarity, Anti-Aliased Telephony DSP & Echo-Immune Barge-In
- **As a** caller listening on an Indian mobile network or laptop speakers,
- **I want** smooth natural Hindi/Hinglish/English pronunciation without abbreviation chopping (`डॉ.`, `ओ.पी.डी.`, `₹800`), metallic aliasing distortion, low volume, or earpiece echo cutting off the bot,
- **So that** every sentence sounds like a trained human BPO specialist from the first syllable (`~0.8–1.2 s` TTFA via clause streaming).
- **Acceptance Criteria:**
  1. `normalize_text_for_tts()` expands Devanagari abbreviations, currency (`₹4,250` -> `4250 रुपये`), percentages, and times (`10:30 AM` -> `10 बजकर 30 मिनट`) before TTS synthesis while preserving formatted display text in transcripts.
  2. `MithiFlashStreamingTTS` splits on complete natural clauses (`split_clauses`) with `8 ms` boundary ramps rather than `12`-character fragments.
  3. `resample_pcm16_linear()` applies a 29-tap Hamming windowed-sinc low-pass anti-aliasing FIR filter before `24 kHz -> 8 kHz` decimation, `_normalize_telephony_pcm()` lifts quiet neural speech toward `-17 dBFS`, and Plivo outbound defaults to `audio/x-mulaw` `80 ms` (`640 B`) frames.
  4. Plivo active-playback barge-in requires `3` consecutive loud frames (`mean_abs > 2600`) to ignore cellular earpiece sidetone while cutting human interruptions cleanly.

### US-4 — Instant Browser Call (Mic / 1-Click Chips / DTMF / Multi-Turn BPO Slots)
- **As a** desktop or mobile evaluator testing right in the browser,
- **I want** to click **Start Browser Call** (or click any **Autonomous Query & Barge-In Chip** directly from `Idle`) and speak or type naturally in Hindi, Hinglish, or English,
- **So that** queries clicked while `Idle` / `CONNECTING` queue smoothly behind the opening disclosure, ASR virama artifacts (`"डॉक्टर् वर्मा से"`) resolve in `< 1 ms`, and speaker bleed does not trigger phantom turns.
- **Acceptance Criteria:**
  1. Clicking a query chip in `Idle` opens `/api/v1/agents/{agent_id}/call`, awaits Turn 0 greeting (`call_ready` + `agent_turn`), then flushes the queued query cleanly (`Query · query`, never false `Intent: confirm`).
  2. Multi-turn slot context (`CallSessionState`) persists selected doctor (`डॉ. वर्मा`), slot (`10:30 AM`), booking confirmation (`OPD-42`), Promise-to-Pay (`PTP-4250`), and COD delivery slots (`delivery_rescheduled`).

### US-5 — Warm Specialist Escalation (`<Dial>` & DTMF `0`)
- **As a** caller who needs a human specialist (or asks an out-of-scope policy question twice),
- **I want** immediate polite handoff to a verified agent via Plivo `<Dial>` (DTMF `0` or `"agent"` / `"transfer to human"`),
- **So that** I reach a real specialist while the console shows a structured `Transferred to Live Specialist` card with masked caller number and last query.
- **Acceptance Criteria:**
  1. Plivo `<Dial>` targets exclusively server-side E.164 `VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER` (zero client/LLM number injection — prevents CWE-20 toll fraud).
  2. Handoff emits `handoff_summary` onto SSE/polling hub and WebSocket without crashing on unresolved calls.

### US-6 — Instant TRAI DND Opt-Out (`DTMF 9` / Verbal Request)
- **As a** recipient who asks not to be called again (`"call mat karo"`, `"stop calling"`, or pressing `9`),
- **I want** active bot speech to stop immediately and my number to be suppressed at once,
- **So that** no follow-up calls are placed under TRAI UCC & RBI 2027 compliance.
- **Acceptance Criteria:**
  1. TTS playback cancels (`clearAudio` / `barge_in_ack`), opt-out is persisted, status flips to `DND Opted Out`, and post-call summary confirms suppression.

### US-7 — Automated Real-Time & Post-Call Resolution Summary
- **As an** operator, compliance auditor, or investor finishing a Plivo or Browser call,
- **I want** a structured **Post-Call Summary Card** generated automatically when the call completes, escalates, opts out, or disconnects—showing outcome status, booking/PTP reference (`OPD-42`, `PTP-4250`), duration, caller queries, compliance checks, and a 1-click Copy button,
- **So that** I always get an audit-ready call wrap-up even if SSE drops or Plivo hangs up from the handset.
- **Acceptance Criteria:**
  1. On carrier call exit (`_serve_call` `finally`), backend calls `build_post_call_summary()`, emits `type: "call_summary"` on `BoundedCallEventHub`, and exposes `GET /api/v1/telephony/calls/{call_id}/summary?token=...`.
  2. On Browser Call end (`should_end`, DTMF `0`/`9`, or manual `hangup`), `voice_agents.py` emits `type: "call_summary"` and `LiveTelephonyDesk.tsx` renders `[data-testid="desk-call-summary-card"]` immediately with deterministic client fallback if WS closes rapidly.
  3. Cloudflare Worker SSE blip or timeout never loses events or summaries because incremental `once=true` polling deduplicates by `seq` and fetches `/summary` on hangup.

---

## 2. End-to-End Sequence Flow (Live Phone & Instant Browser Call)

```mermaid
sequenceDiagram
    autonumber
    actor Caller as Customer / Phone (+91)
    participant UI as LiveTelephonyDesk UI
    participant GW as Cloudflare Worker Gateway
    participant API as VaaniSetu FastAPI Backend
    participant Plivo as Plivo PSTN (+91 80 6434 2356)
    participant Engine as BPO Orchestrator + Anti-Aliased TTS

    alt Live Phone (+91 Plivo) Outbound or Inbound
        UI->>GW: POST /api/v1/telephony/live-call (X-Demo-Pin, agent_id)
        GW->>API: Proxy + SSRF + SQLite WAL Rate-Limit
        API->>Plivo: POST /Call/ (answer_url=.../plivo/answer?codec=mulaw&agent_id=...)
        API-->>UI: { call_id, masked_to, transcript_token, status: "ringing" }
        UI->>GW: EventSource /calls/{call_id}/events + 2.5s seq-deduped poll
        Plivo->>API: POST /plivo/answer (V3 Sig + Nonce + 300s skew check)
        API-->>Plivo: <Stream bidirectional="true">wss://.../ws/plivo</Stream>
        Plivo->>API: WS start + 8 kHz u-law media
        API->>Engine: Native Hindi Disclosure -> Mithi Clause Stream -> 29-tap LP -> 80ms u-law
        API-->>Plivo: playAudio 80ms chunks (clause-by-clause TTFA < 1.2s)
    else Instant Browser Call
        UI->>API: WS /api/v1/agents/{agent_id}/call (queues chips while CONNECTING)
        API-->>UI: call_ready + Native Hindi Opening + 24 kHz TTS PCM
        UI->>API: Echo-gated Mic PCM OR user_text chip
    end

    loop Smooth Multi-Turn BPO Conversation
        Caller->>API: Voice / Text Query ("डॉक्टर् वर्मा से")
        API->>Engine: Virama-safe Slot Engine (< 1ms) + TTS Normalize
        Engine-->>API: Dr. Verma 10:30 AM, Rs 800 (0.96 conf) -> Confirmed OPD-42
        API-->>UI: agent_turn / SSE / Poll update + Normalized Audio
    end

    API-->>UI: finally: call_summary (Duration, Ref OPD-42, Compliance ✓)
    UI->>GW: GET /calls/{call_id}/summary (fallback fetch on Hang Up)
```

---

## 3. State Lifecycle Diagram

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Dialing: Call Phone Now (+91 Plivo)
    Idle --> Ringing: Start Browser Call / Chip Click (queued)
    Dialing --> Ringing: Plivo Request UUID Issued
    Ringing --> Connected: call_ready / Plivo Stream start
    Connected --> Connected: BPO Slots / Anti-Aliased Clause Audio / Echo-Immune Barge-In
    Connected --> Escalated: DTMF 0 / Explicit Agent / 2-Turn Policy
    Connected --> DND_OptOut: DTMF 9 / Stop Calling Cue
    Connected --> CallSummary: Hang Up / Plivo Stop / Closing
    Escalated --> CallSummary: Handoff Card + Transfer Summary
    DND_OptOut --> CallSummary: Suppression Confirmation Summary
    CallSummary --> Idle: Ready for Next Call
```

---

## 4. Security & Reliability Checklist
| Scenario | System Behaviour |
|---|---|
| Duplicate keys / edited PIN in `.env` | Single active block in `.env` + `get_runtime_env()` `O(1)` `mtime` hot reload |
| 24 kHz -> 8 kHz telephony aliasing | 29-tap Hamming windowed-sinc low-pass FIR filter in `resample_pcm16_linear` |
| Soft TTS level / Plivo chunk drops | `-17 dBFS` `_normalize_telephony_pcm` + `audio/x-mulaw` `80 ms` (`640 B`) frames |
| Abbreviation splitting mid-word | `normalize_text_for_tts` expands `डॉ.`, `ओ.पी.डी.`, `₹800`, `10:30 AM`; `clause_chunker` skips `डॉ.` |
| GSM sidetone / speaker self-barge-in | Plivo requires `3` consecutive loud frames (`mean_abs > 2600`); UI gates `0.095` RMS x2 + `260 ms` tail |
| Missing wrap-up / SSE drop on Cloudflare | `finally:` emits `call_summary`; `/calls/{id}/summary` + `2.5s` `seq`-deduped fallback poll restore all turns |
| Call-transfer toll fraud | `<Dial>` destination restricted to server env `VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER` |
