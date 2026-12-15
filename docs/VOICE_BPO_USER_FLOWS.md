# VaaniSetu Voice BPO — Complete User Stories, Architecture & End-to-End Call Flows

**Scope:** `/products/voice-agents` (**VaaniSetu Live Telephony Desk**)  
**Modes Supported:** `Live Phone (+91 Plivo PSTN · 8 kHz)` and `Instant Browser Call (Web Audio + 8 kHz PSTN / 24 kHz HD)`  
**Zero Disk Audio:** `0 bytes` of raw caller audio persisted on compute servers; all caller numbers DPDP-masked (`+91 ••••••XXXX`).

---

## 1. Personas & User Stories

### US-1 — Outbound PIN-Gated Live Phone Call to Allowlisted +91 Mobile
- **As a** BFSI / Hospital / E-Commerce operator or founder running a live investor demonstration,
- **I want** to select an industry desk (`BFSI RBI-2027 Recovery`, `E-Commerce 2-Hr COD/NDR`, or `Hospital / Clinic Appointment & Rx Desk`), enter the `X-Demo-Pin` (synced cleanly with `.env` `VAANISETU_DEMO_CALL_PIN`), confirm my pre-verified `+91` mobile, and click **Call Phone Now**,
- **So that** Plivo immediately rings my phone from `+91 80 6434 2356`, opens an authenticated bidirectional 8 kHz stream, delivers the opening AI & recording disclosure, solves queries naturally in Hindi/Hinglish/English, transfers via `<Dial>` when requested (`0` / `"agent"`), and streams the live transcript and latency telemetry onto `/products/voice-agents`.

### US-2 — 24x7 Inbound Customer Call to Live Plivo Bangalore DID (`+91 80 6434 2356`)
- **As an** Indian patient, borrower, or shopper dialing `+91 80 6434 2356` at any hour,
- **I want** immediate human-like voice service in my spoken language without robotic dead-ends,
- **So that** I can book an OPD doctor slot (e.g., *"डॉक्टर वर्मा से"* -> *"हाँ जी, 10:30 बुक कर दो"* -> Token `OPD-42`), check EMI due dates / foreclosure rules / Promise-to-Pay, reschedule COD parcel delivery, press `9` for instant TRAI DND opt-out, or press `0` to ring a live human specialist while the supervisor watches every turn live via signed SSE (`Sync Inbound Stream`).

### US-3 — Instant Browser Call (Mic + 1-Click Chips + DTMF + 8 kHz Telephony Simulation)
- **As a** evaluator testing directly in Chrome/Edge without picking up a mobile phone,
- **I want** to click **Start Browser Call** (or click any **Autonomous Query & Barge-In Chip** directly from `Idle`) and speak naturally in Hindi, Hinglish, or English—including mid-sentence interruptions (`< 20 ms` barge-in),
- **So that** my query queues seamlessly until `call_ready`, speaker audio does not self-interrupt the microphone, multi-turn BPO slot state remembers context across turns, and DTMF `0`/`9` executes escalation or DND opt-out cleanly.

### US-4 — Anti-Hallucination & Safe Specialist Escalation
- **As a** Compliance Officer (RBI Recovery 2027 · TRAI UCC · DPDP 2023),
- **I want** deterministic output guardrails blocking any OTP/PIN/CVV solicitation, masked phone rendering (`+91 ••••••XXXX`), E.164 server-locked Plivo `<Dial>` transfers, and live compliance checklist ticks,
- **So that** no prompt injection or out-of-scope question ever leaks sensitive data or traps a customer in loops.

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
    participant Engine as Stateful BPO Orchestrator

    alt Live Phone (+91 Plivo) Outbound or Inbound
        UI->>GW: POST /api/v1/telephony/live-call (X-Demo-Pin, +919899346183)
        GW->>API: Proxy + SSRF & Rate-Limit (SQLite WAL 3/hr)
        API->>Plivo: POST /Call/ (from +918064342356, answer_url=.../plivo/answer?codec=pcm8)
        API-->>UI: { call_id, masked_to, transcript_token, status: "ringing" }
        UI->>GW: EventSource /calls/{call_id}/events?token=...
        Plivo->>API: POST /plivo/answer (V3 Sig + Nonce + 300s skew check)
        API-->>Plivo: <Stream bidirectional="true" keepCallAlive="true">wss://.../ws/plivo</Stream>
        Plivo->>API: WS start + 8 kHz PCM media
        API->>Engine: Turn 0 Opening AI + Recording + Grievance Disclosure
        API-->>Plivo: playAudio 8 kHz + checkpoint mark
    else Instant Browser Call
        UI->>API: WS /api/v1/agents/{agent_id}/call (queues chips while CONNECTING)
        API-->>UI: call_ready + Opening Turn 0 Disclosure + 24 kHz TTS PCM
        UI->>API: Mic Worklet (echo-gated 16 kHz PCM) OR user_text chip
    end

    loop Smooth Multi-Turn BPO Conversation
        Caller->>API: Voice / Text Query ("डॉक्टर वर्मा से")
        API->>Engine: Stateful Slot Engine + Multilingual KB + Compact LLM (think:false)
        Engine-->>API: CallTurnDecision (offer 10:30 AM slot, Rs. 800, 0.96 conf)
        API-->>UI: agent_turn / SSE update + 24 kHz TTS / Plivo 8 kHz playAudio
        Caller->>API: Confirms ("हाँ जी, बुक कर दो")
        Engine-->>API: Booking Confirmed (Token OPD-42) + Follow-up check
    end

    opt Escalation (DTMF 0 / "human agent") or DND (DTMF 9)
        Caller->>API: DTMF 0 or "Transfer to human"
        API->>Plivo: POST /Call/{CallUUID}/ -> <Dial>VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER</Dial>
        API-->>UI: handoff_summary card ("Transferred to Live Specialist")
    end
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
    Connected --> Connected: BPO Multi-Turn Slots / Barge-In / DTMF 1-8,*
    Connected --> Escalated: DTMF 0 / Explicit Agent / Policy Unresolved
    Connected --> DND_OptOut: DTMF 9 / Stop Calling Cue
    Connected --> Idle: Polite Closing / Hang Up / #
    Escalated --> Idle: Reset Preset
    DND_OptOut --> Idle: Reset Preset
```

---

## 4. Complete Multi-Turn BPO Dialogue Journeys

### A. Hospital OPD & Follow-Up Desk (`agent_hospital_opd`)
1. **Agent (Opening Disclosure):** *"नमस्ते! मैं वाणीसेतु हॉस्पिटल एआई डेस्क से बोल रही हूँ। यह कॉल गुणवत्ता के लिए रिकॉर्ड की जा रही है। बताइए, आपको किस विभाग या डॉक्टर के लिए ओ.पी.डी. अपॉइंटमेंट चाहिए?"*
2. **Caller:** *"डॉक्टर वर्मा से"* (previously failed with KB miss -> now matches `bpo_slot_offer` in `< 1 ms`)
3. **Agent:** *"जी ज़रूर, डॉ. वर्मा (कार्डियोलॉजी) कल सुबह 10:30 AM और दोपहर बाद उपलब्ध हैं; परामर्श शुल्क ₹800 है। क्या मैं कल 10:30 AM का स्लॉट आपके नाम पर बुक कर दूँ?"*
4. **Caller:** *"हाँ जी, बुक कर दो"*
5. **Agent:** *"आपका अपॉइंटमेंट डॉ. वर्मा के लिए कल 10:30 AM पर कन्फर्म हो गया है (टोकन OPD-42)। कृपया 15 मिनट पहले डेस्क पर पहुँचें। क्या आपको प्रिस्क्रिप्शन रिफिल या कोई अन्य जानकारी चाहिए?"*
6. **Caller:** *"धन्यवाद"* -> Warm closing without dropping prematurely during booking.

### B. BFSI RBI-2027 Recovery Desk (`agent_bfsi_trai`)
1. **Agent (Opening + RBI 2027 Disclosure):** Speaks verified AI identity, recording notice, zero-OTP/PIN guarantee, and grievance helpline `1800-103-2027`.
2. **Caller:** *"मेरा ईएमआई कितना है?"* -> Confirmed **Rs. 4,250** due on **10th** via UPI autopay/netbanking.
3. **Caller:** *"फोरक्लोजर चार्ज?"* -> Floating-rate **0%** / Fixed-rate **2% + GST**.
4. **Caller:** *"10 तारीख को UPI से भर दूँगा"* -> Logs Promise-to-Pay cleanly (`bpo_ptp_logged`) + SMS UPI link reminder.

### C. E-Commerce 2-Hr COD/NDR Desk (`agent_logistics_pod`)
1. **Agent:** Greets caller with Rs. 1,490 COD parcel 2-hour dispatch alert.
2. **Caller:** *"कल सुबह 10 AM स्लॉट कर दो"* -> Reschedules to `10:00 AM–12:00 PM` + reinforces 4-digit SMS delivery OTP safety (never UPI PIN).

---

## 5. Edge Cases & Security Guarantees Checklist
| Scenario | System Behaviour |
|---|---|
| PIN edited in `.env` after startup | `get_runtime_env()` reads fresh `.env` via `O(1)` `mtime` check when `VAANISETU_ALLOW_DOTENV_RELOAD=1` |
| Chip clicked while `Idle` / WS `CONNECTING` | Query pushed into `pendingCallerTurnsRef`, auto-flushed cleanly once `agent_turn` greeting opens |
| Laptop speaker bleed during TTS | Higher echo barge-in gate (`rms >= 0.095` x 2 frames) + `260 ms` post-playback tail holdoff |
| Plivo `POST` without query params | V3 HMAC checks canonical `base_url` without dangling `?` + `.sorted_fields.nonce` |
| Plivo `<Stream>` WS `wss://` vs `https://` | `verify_plivo_signature` validates HMAC against both schemes on WebSocket upgrades |
| Plivo DTMF `0` or top-level `digit` field | Parsed from either `event.digit` or `event.dtmf.digit`; `<Dial>` strictly locked to `VAANISETU_HUMAN_AGENT_TRANSFER_NUMBER` |
| Prompt injection asking for OTP / model tags | `_FORBIDDEN_OUTPUT_RE` + `guardrail_blocked_output` forces clean non-leaking escalation |
