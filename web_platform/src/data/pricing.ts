export interface OpdApiTierSpec {
  id: 'developer' | 'growth' | 'enterprise' | 'batch_offpeak';
  name: string;
  baseInr: number;
  includedImgs: number;
  overageInr: number;
  voiceInr: number;
  summary: string;
}

export const OPD_API_TIERS: readonly OpdApiTierSpec[] = [
  {
    id: 'developer',
    name: 'Developer / Sandbox',
    baseInr: 0,
    includedImgs: 250,
    overageInr: 1.5,
    voiceInr: 0.75,
    summary: 'Healthtech startups, indie clinics & integration tests',
  },
  {
    id: 'growth',
    name: 'Growth API',
    baseInr: 15000,
    includedImgs: 20000,
    overageInr: 0.65,
    voiceInr: 0.5,
    summary: 'Clinics, telemedicine apps, pharmacy chains & HMIS/EMR',
  },
  {
    id: 'enterprise',
    name: 'Enterprise Sovereign',
    baseInr: 75000,
    includedImgs: 150000,
    overageInr: 0.4,
    voiceInr: 0.35,
    summary: 'Hospital chains, TPAs/insurers & ABDM M1/M2 integrators',
  },
  {
    id: 'batch_offpeak',
    name: 'Off-Peak Batch API',
    baseInr: 50000,
    includedImgs: 200000,
    overageInr: 0.22,
    voiceInr: 0.3,
    summary: 'Async night-queue claims back-office & archives (20:00–07:00 IST)',
  },
];

export function computeMonthlyCosts(minutes: number) {
  const sarvam = Math.round(minutes * 3.5);
  const bolna = Math.round(minutes * 5.52);
  const vaani =
    minutes <= 5000
      ? 2999
      : minutes <= 30000
        ? 14999
        : Math.round(14999 + (minutes - 30000) * 0.25);
  return {
    sarvam,
    bolna,
    vaani,
    savedMin: Math.max(0, sarvam - vaani),
    savedMax: Math.max(0, bolna - vaani),
  };
}
