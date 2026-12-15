export type TelephonyCallStatus =
  | 'Idle'
  | 'Dialing'
  | 'Ringing'
  | 'Connected'
  | 'Escalated to Human'
  | 'DND Opted Out';

export type ShortReplyCategory = 'confirm' | 'reschedule' | 'escalate' | 'opt_out' | 'query';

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
    callerLabel: '+91 80 ••••••2356 · EMI & KYC Desk',
    openingDisclosure:
      'Namaskar. Main VaaniSetu Banking AI assistant hoon. Yeh call quality ke liye recorded hai aur bank kabhi OTP ya PIN nahi poochta. Grievance ke liye 1800-103-2027 par sampark karein. Live agent ke liye 0 ya DND ke liye 9 dabayein.',
    quickReplies: [
      {
        text: 'Mera EMI due date kya hai?',
        intent: 'confirm',
        agentReply:
          'Aapka verified monthly EMI Rs. 4,250 har mahine ki 10 tarikh ko due hota hai. Aap UPI autopay se bina extra fee pay kar sakte hain.',
        badge: 'KB Grounded · EMI Schedule',
      },
      {
        text: 'Foreclosure charges kitne hain?',
        intent: 'confirm',
        agentReply:
          'Floating-rate retail loans par zero foreclosure charge lagta hai, aur fixed-rate par 2% plus GST schedule applicable hota hai.',
        badge: 'KB Grounded · Policy',
      },
      {
        text: 'I want to speak to a human agent',
        intent: 'escalate',
        agentReply:
          'Main aapko abhi hamare live specialist agent se jod rahi hoon, kripaya line par rahein.',
        badge: 'Live Specialist Handoff',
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
    callerLabel: '+91 80 ••••••2356 · COD Dispatch',
    openingDisclosure:
      'Namaste / Vanakkam! Main VaaniSetu Delivery AI assistant hoon (call recorded). Aapka Rs. 1,490 COD parcel 2 ghante mein dispatch hoga — kya slot confirm karein?',
    quickReplies: [
      {
        text: 'Mera COD parcel kab deliver hoga?',
        intent: 'confirm',
        agentReply:
          'Aapka COD parcel Rs. 1,490 agle 2 ghante mein dispatch scheduled hai; aap kal 10 AM–12 PM slot bhi choose kar sakte hain.',
        badge: 'KB Grounded · COD Status',
      },
      {
        text: 'Haan ji, kal baat karna',
        intent: 'reschedule',
        agentReply:
          'Noted — callback aur delivery reminder kal ke permitted TRAI window ke liye scheduled ho gaya hai.',
        badge: 'TRAI Callback Scheduled',
      },
      {
        text: 'Transfer to human',
        intent: 'escalate',
        agentReply:
          'Connecting you straight to our hub dispatch coordinator now with transcript context.',
        badge: 'Live Hub Handoff',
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
    callerLabel: '+91 80 ••••••2356 · OPD & Rx Desk',
    openingDisclosure:
      'Namaste! Main VaaniSetu Hospital OPD AI assistant hoon (call recorded for quality). Kal subah 10:30 AM Cardiology OPD aur Rx follow-up slot confirm karein?',
    quickReplies: [
      {
        text: 'Cardiology OPD timings kya hain?',
        intent: 'confirm',
        agentReply:
          'OPD desk 9:00 AM se 6:00 PM tak khula rehta hai. Kal subah 10:30 AM Cardiology OPD slot available hai (Token OPD-42).',
        badge: 'KB Grounded · OPD Desk',
      },
      {
        text: 'Haan ji, kal baat karna',
        intent: 'reschedule',
        agentReply:
          'Ji zaroor — OPD desk kal subah 09:30 AM par aapko call karke slot confirm karega.',
        badge: 'OPD Callback Queued',
      },
      {
        text: 'Transfer to human',
        intent: 'escalate',
        agentReply:
          'Transferring you to the OPD nurse coordinator right away with your token context.',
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

export function maskPhoneDpdp(raw: string): string {
  const digits = (raw || '').replace(/\D/g, '');
  if (digits.length < 4) return raw;
  return `+91 ${'•'.repeat(6)}${digits.slice(-4)}`;
}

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

export function mapShortReplyIntent(rawTextOrIntent: string): ShortReplyCategory {
  const low = rawTextOrIntent.trim().toLowerCase();
  if (/opt_out|dnd|stop|mat call|unsubscribe|\b9\b/.test(low)) {
    return 'opt_out';
  }
  if (/escalate|human|agent|manager|supervisor|transfer|\b0\b/.test(low)) {
    return 'escalate';
  }
  if (/schedule|callback|kal|baad|later|busy|\b3\b/.test(low)) {
    return 'reschedule';
  }
  if (
    /^(?:confirm|haan(?:\s+ji)?|yes|ok(?:ay)?|ji|theek hai|sari|aam|avunu|1)$/.test(low) ||
    low.includes('confirm_agree')
  ) {
    return 'confirm';
  }
  return 'query';
}
