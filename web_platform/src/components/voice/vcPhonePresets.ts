export type SimulatorCallStatus =
  | 'Idle'
  | 'Ringing'
  | 'Connected'
  | 'Escalated to Human'
  | 'DND Opted Out';

export type ShortReplyCategory = 'confirm' | 'reschedule' | 'escalate' | 'opt_out';

export interface VoiceScenarioPreset {
  id: 'bfsi_rbi_2027' | 'ecommerce_cod_ndr' | 'hospital_opd_rx';
  label: string;
  shortLabel: string;
  agentId: string;
  languageCode: string;
  languageLabel: string;
  complianceMode: 'rbi_recovery_2027' | 'trai_standard';
  complianceLabel: string;
  grievanceContact: string;
  callerLabel: string;
  openingDisclosure: string;
  quickReplies: ReadonlyArray<{
    text: string;
    intent: ShortReplyCategory;
    agentReply: string;
    badge: string;
  }>;
}

export const VOICE_SCENARIO_PRESETS: ReadonlyArray<VoiceScenarioPreset> = [
  {
    id: 'bfsi_rbi_2027',
    label: 'BFSI RBI-2027 Recovery',
    shortLabel: 'BFSI RBI-2027 Recovery',
    agentId: 'agent_bfsi_trai',
    languageCode: 'hi',
    languageLabel: 'Hindi / Hinglish',
    complianceMode: 'rbi_recovery_2027',
    complianceLabel: 'RBI Recovery 2027',
    grievanceContact: 'grievance@vaanisetu-bfsi.in · 1800-103-2027',
    callerLabel: '+91 98XXX XX412 · EMI Concierge',
    openingDisclosure:
      'Namaskar. Main VaaniSetu AI assistant hoon. Yeh call audit aur quality ke liye recorded hai. Recovery grievance ke liye 1800-103-2027 par sampark karein. Human agent ke liye 0 ya DND opt-out ke liye 9 dabayein.',
    quickReplies: [
      {
        text: 'Haan ji, kal baat karna',
        intent: 'reschedule',
        agentReply:
          'Ji bilkul — kal subah 11:00 AM IST RBI window ke liye callback schedule kar diya gaya hai. Dhanyawad!',
        badge: 'Short-Reply <250ms · Callback Logged',
      },
      {
        text: 'Main abhi busy hoon',
        intent: 'reschedule',
        agentReply:
          'Samajh gayi, aapka samay note kar liya hai. Hum 4 ghante baad RBI calling window mein hi contact karenge.',
        badge: 'Auto-Fix Guard · Attempt 1/3',
      },
      {
        text: 'Transfer to human',
        intent: 'escalate',
        agentReply:
          'Aapko abhi senior grievance officer queue mein warm-transfer kiya ja raha hai. Kripaya line par rahein.',
        badge: 'Warm Human Escalation',
      },
    ],
  },
  {
    id: 'ecommerce_cod_ndr',
    label: 'E-Commerce 2-Hr COD/NDR',
    shortLabel: 'E-Commerce 2-Hr COD/NDR',
    agentId: 'agent_logistics_pod',
    languageCode: 'ta',
    languageLabel: 'Hindi / Tamil / Telugu',
    complianceMode: 'trai_standard',
    complianceLabel: 'TRAI 09:00–21:00',
    grievanceContact: 'desk@vaanisetu-commerce.in · 1800-204-8820',
    callerLabel: '+91 94XXX XX809 · COD Dispatch',
    openingDisclosure:
      'Namaste / Vanakkam! Main VaaniSetu Delivery AI assistant hoon (call recorded). Aapka ₹1,490 COD parcel 2 ghante mein dispatch hoga — kya address confirm karein?',
    quickReplies: [
      {
        text: 'Haan ji, kal baat karna',
        intent: 'reschedule',
        agentReply:
          'Noted! Delivery tomorrow 10 AM–12 PM slot ke liye reschedule kar di gayi hai. SMS receipt bhej di gayi hai.',
        badge: 'NDR Rescheduled · RTO Saved',
      },
      {
        text: 'Main abhi busy hoon',
        intent: 'reschedule',
        agentReply:
          'No problem! Hum 2 ghante mein WhatsApp confirmation ping aur TRAI-safe callback bhej denge.',
        badge: 'TRAI Window Respected',
      },
      {
        text: 'Transfer to human',
        intent: 'escalate',
        agentReply:
          'Connecting you straight to our hub dispatch coordinator now. Context summary shared with zero raw audio stored.',
        badge: 'Hub Escalation Ready',
      },
    ],
  },
  {
    id: 'hospital_opd_rx',
    label: 'Hospital / Clinic Appointment & Rx Desk',
    shortLabel: 'Hospital / Clinic Appointment & Rx Desk',
    agentId: 'agent_hospital_opd',
    languageCode: 'hi',
    languageLabel: 'English / Hindi / Marathi',
    complianceMode: 'trai_standard',
    complianceLabel: 'TRAI 09:00–21:00',
    grievanceContact: 'opd-care@vaanisetu-health.in · 1800-112-4090',
    callerLabel: '+91 97XXX XX315 · OPD & Rx Desk',
    openingDisclosure:
      'Namaste! Main VaaniSetu Hospital OPD AI assistant hoon (call recorded for quality). Kal subah 10:30 AM Cardiology OPD aur Rx follow-up slot confirm karein?',
    quickReplies: [
      {
        text: 'Haan ji, kal baat karna',
        intent: 'reschedule',
        agentReply:
          'Ji zaroor — OPD desk kal subah 09:30 AM par aapko call karke slot aur Rx summary confirm karega.',
        badge: 'OPD Callback Queued',
      },
      {
        text: 'Main abhi busy hoon',
        intent: 'reschedule',
        agentReply:
          'Theek hai, humne aapki booking hold par rakhi hai aur shaam 5:00 PM IST ke liye reminder set kar diya hai.',
        badge: 'DPDP Masked Summary',
      },
      {
        text: 'Transfer to human',
        intent: 'escalate',
        agentReply:
          'Transferring you to the OPD nurse coordinator immediately with your patient token context.',
        badge: 'Clinical Handoff',
      },
    ],
  },
];

export const DTMF_KEYPAD_ROWS: ReadonlyArray<ReadonlyArray<{ digit: string; sub: string }>> = [
  [
    { digit: '1', sub: 'Confirm' },
    { digit: '2', sub: 'Deny' },
    { digit: '3', sub: 'Later' },
  ],
  [
    { digit: '4', sub: 'GHI' },
    { digit: '5', sub: 'JKL' },
    { digit: '6', sub: 'MNO' },
  ],
  [
    { digit: '7', sub: 'PQRS' },
    { digit: '8', sub: 'TUV' },
    { digit: '9', sub: 'DND Opt-Out' },
  ],
  [
    { digit: '*', sub: 'Repeat' },
    { digit: '0', sub: 'Human' },
    { digit: '#', sub: 'End' },
  ],
];

export function formatMmSs(totalSec: number): string {
  const safe = Math.max(0, Math.floor(totalSec));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function getIstClockSnapshot(now = new Date()): {
  timeLabel: string;
  rbiWindowOpen: boolean;
  traiWindowOpen: boolean;
} {
  try {
    const fmt = new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    });
    const parts = fmt.formatToParts(now);
    const hour = Number(parts.find((p) => p.type === 'hour')?.value ?? '12');
    const minute = Number(parts.find((p) => p.type === 'minute')?.value ?? '00');
    const second = Number(parts.find((p) => p.type === 'second')?.value ?? '00');
    const pad = (n: number) => String(Number.isFinite(n) ? n : 0).padStart(2, '0');
    return {
      timeLabel: `${pad(hour)}:${pad(minute)}:${pad(second)} IST`,
      rbiWindowOpen: hour >= 8 && hour < 19,
      traiWindowOpen: hour >= 9 && hour < 21,
    };
  } catch {
    return { timeLabel: '12:00:00 IST', rbiWindowOpen: true, traiWindowOpen: true };
  }
}

export function mapShortReplyIntent(
  rawTextOrIntent: string,
): ShortReplyCategory {
  const low = rawTextOrIntent.trim().toLowerCase();
  if (/opt_out|dnd|stop|mat call|unsubscribe|\b9\b/.test(low)) {
    return 'opt_out';
  }
  if (/escalate|human|agent|manager|transfer|\b0\b/.test(low)) {
    return 'escalate';
  }
  if (/schedule|callback|kal|baad|later|busy|\b3\b/.test(low)) {
    return 'reschedule';
  }
  return 'confirm';
}
