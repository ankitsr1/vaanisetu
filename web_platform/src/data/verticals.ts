export interface IndustryVerticalPlaybook {
  slug: string;
  label: string;
  badge: string;
  title: string;
  summary: string;
  kpis: {
    cost_per_min_inr: number;
    resolution_rate_pct: number;
    avg_handle_sec: number;
    trai_violations: number;
  };
  workflows: string[];
  sample_dialogue: { user: string; intent: string };
  api_stack: string[];
  target_route: string;
}

export const VERTICAL_PLAYBOOKS_6: IndustryVerticalPlaybook[] = [
  {
    slug: 'bfsi',
    label: 'BFSI & Collections',
    badge: 'TRAI 09:00–21:00 IST DND ENFORCED',
    title: 'BFSI & Loan Collections — Vernacular EMI & KYC Automation',
    summary:
      'Automate EMI due reminders, overdue resolution, KYC document checks, and card onboarding across 22 Indian languages with programmatic TRAI quiet-hours and 0 B raw audio persistence.',
    kpis: { cost_per_min_inr: 0.55, resolution_rate_pct: 87.4, avg_handle_sec: 74, trai_violations: 0 },
    workflows: ['TRAI 09–21 IST Window Guard', 'EMI Payment-Link SMS/WhatsApp Retry', 'DND Immediate Opt-Out'],
    sample_dialogue: { user: 'Haan ji, kal subah payment link bhej dijiye.', intent: 'schedule_callback' },
    api_stack: ['vaani-pulse-v2', 'vaani-bridge-v2', 'vaani-voice-hd', 'vaani-agent-v2'],
    target_route: '/products/voice-agents',
  },
  {
    slug: 'recruitment',
    label: 'AI Recruitment',
    badge: 'HIGH-VOLUME VERNACULAR SCREENING',
    title: 'AI Recruitment — Regional Candidate Screening & Interview Scheduling',
    summary:
      'Screen blue-collar, gig, healthcare, and enterprise engineering candidates across regional dialects in sub-second real time, verify shift readiness, and push structured scores to your ATS.',
    kpis: { cost_per_min_inr: 0.48, resolution_rate_pct: 91.2, avg_handle_sec: 92, trai_violations: 0 },
    workflows: ['Missed-Call Instant Callback', 'Skill & Shift Rubric Extraction', 'Calendar Slot Confirmation'],
    sample_dialogue: { user: 'Yes, Bengaluru Whitefield night shift works for me.', intent: 'affirm_confirm' },
    api_stack: ['vaani-pulse-v2', 'vaani-voice-hd', 'vaani-agent-v2'],
    target_route: '/products/voice-agents',
  },
  {
    slug: 'ecommerce',
    label: 'E-Commerce & D2C',
    badge: 'COD RTO REDUCTION · -38% RETURNS',
    title: 'E-Commerce & D2C — Tier-2/3 COD Confirmation & NDR Recovery',
    summary:
      "Confirm cash-on-delivery orders with ultra-low-latency short-reply detection ('Haan ji', 'Sari', 'Cancel'), re-attempt failed NDR deliveries, and update order status via webhook.",
    kpis: { cost_per_min_inr: 0.42, resolution_rate_pct: 89.6, avg_handle_sec: 48, trai_violations: 0 },
    workflows: ['15-Min Pre-Dispatch COD Ping', 'NDR Landmark Clarification', 'Prepaid Discount Upsell'],
    sample_dialogue: { user: 'Sari anna, please confirm address near Gandhi Nagar gate.', intent: 'affirm_confirm' },
    api_stack: ['vaani-pulse-v2', 'vaani-bridge-v2', 'vaani-agent-v2'],
    target_route: '/products/voice-agents',
  },
  {
    slug: 'logistics',
    label: 'Logistics & Dispatch',
    badge: 'AIRPLANE-MODE HIGHWAYS · POD OCR',
    title: 'Logistics & Dispatch — Driver ETA Check-Ins & Proof-of-Delivery OCR',
    summary:
      'Reach inter-state fleet drivers across Punjabi, Tamil, Telugu, Marathi, and Hindi with road-noise suppression, plus extract LR numbers and GSTIN totals from crumpled cab bills in seconds.',
    kpis: { cost_per_min_inr: 0.38, resolution_rate_pct: 92.8, avg_handle_sec: 56, trai_violations: 0 },
    workflows: ['Highway Dead-Zone Offline Pack', 'LR/GSTIN Mod-36 POD Verification', 'Dock Slot Reassignment'],
    sample_dialogue: { user: 'Gadi Pune toll naka cross kar chuki hai.', intent: 'open_utterance_route' },
    api_stack: ['vaani-pulse-v2', 'vaani-vision-v2', 'vaani-bridge-v2'],
    target_route: '/products/edge',
  },
  {
    slug: 'customer-support',
    label: 'Customer Support & OPD',
    badge: '24×7 ZERO-WAIT HELPDESK',
    title: 'Customer Support & Hospital OPDs — Instant Resolution & Barge-In',
    summary:
      'Handle high-volume support tickets, clinic appointments, and Rx lookups with instant VAD barge-in, 180° Counter Mode on desk tablets, and automatic warm transfer to human supervisors.',
    kpis: { cost_per_min_inr: 0.5, resolution_rate_pct: 88.9, avg_handle_sec: 81, trai_violations: 0 },
    workflows: ['Low-Confidence Human Escalation', 'Document Q&A Read-Aloud', 'CSAT Auto-Monitoring'],
    sample_dialogue: { user: 'Agent se baat karni hai please.', intent: 'escalate_human' },
    api_stack: ['vaani-pulse-v2', 'vaani-voice-hd', 'vaani-vision-v2'],
    target_route: '/products/document-ai',
  },
  {
    slug: 'bpo',
    label: 'BPO & Enterprise Desk',
    badge: 'ON-PREM VPC & WHITE-LABEL READY',
    title: 'BPO & Enterprise Contact Centers — Sovereign Orchestration at Scale',
    summary:
      'Deploy dedicated multi-tenant voice queues for enterprise BPO seats with strict DPDP Act 2023 zero-disk retention, SIP trunk integration, and automated QA scorecard audits.',
    kpis: { cost_per_min_inr: 0.45, resolution_rate_pct: 90.5, avg_handle_sec: 69, trai_violations: 0 },
    workflows: ['SIP / Exotel / Plivo Multi-Carrier', '100% Automated QA Monitoring', 'Partner Margin Billing'],
    sample_dialogue: { user: 'Confirm my booking and send WhatsApp receipt.', intent: 'affirm_confirm' },
    api_stack: ['vaani-agent-v2', 'vaani-pulse-v2', 'vaani-bridge-v2', 'vaani-voice-hd'],
    target_route: '/partners',
  },
];
