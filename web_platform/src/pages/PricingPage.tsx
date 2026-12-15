import React from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2 } from 'lucide-react';
import { SavingsCalculator } from '../components/SavingsCalculator';
import { OpdApiPricingSection } from '../components/opd/OpdApiPricingSection';

const PLANS = [
  {
    name: 'Bharat Citizen & Offline',
    price: '₹0 Free Forever',
    sub: 'Optional ₹29/wk or ₹99/mo UPI Cloud Sachet',
    features: [
      'Unlimited Airplane-Mode S2S across 22 Indian languages',
      'Offline 188 MB ASR + 331 MB Direct 22×22 MT packs',
      '6-Digit PIN Hometown Picker & 180° Face-to-Face view',
      '0 Bytes stored on disk (DPDP safe)',
    ],
    cta: 'Start Speaking Free',
    to: '/products/speech-to-speech',
    highlight: false,
  },
  {
    name: 'Clinic Desk & SMB Agents',
    price: '₹2,999 – ₹14,999 / mo',
    sub: 'Zero meter anxiety on Sovereign Node or Hybrid Cloud L4',
    features: [
      'Unlimited OPD / Counter S2S & 5-Pillar Document AI',
      'Interactive BBox grounding, Ask-Doc Q&A & .xlsx export',
      'TRAI 09:00–21:00 IST DND Voice Agent Studio + Insights',
      'Content Studio voices, dubbing & DPDP consent cloning',
    ],
    cta: 'Try Voice Agent Studio',
    to: '/products/voice-agents',
    highlight: true,
  },
  {
    name: 'Enterprise OEM & Air-Gapped L4',
    price: '₹15–₹35 / device / yr',
    sub: 'Commercial-clean MIT / Apache-2.0 SDK & On-Prem Docker',
    features: [
      'Embeddable Android / iOS / Web SDK with SHA-256 packs',
      'Air-gapped NVIDIA L4 / A100 hospital or BFSI appliance',
      '11-Tool vaanisetu-mcp + strict commercial_clean lock',
      'Zero external SaaS proxies or telemetry egress',
    ],
    cta: 'Inspect Security & SDK',
    to: '/security',
    highlight: false,
  },
];

export const PricingPage: React.FC = () => (
  <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
    <div className="mb-8 max-w-3xl">
      <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
        Transparent Bharat Economics
      </span>
      <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
        Start Free Offline. Scale Without Per-Minute Tax.
      </h1>
    </div>

    <div className="mb-10 grid gap-6 lg:grid-cols-3">
      {PLANS.map((plan) => (
        <div
          key={plan.name}
          className="vs-card flex flex-col justify-between p-6"
          style={{
            borderColor: plan.highlight ? 'var(--brand-saffron)' : 'var(--border-hairline)',
            boxShadow: plan.highlight ? '0 22px 50px -16px rgba(242,100,25,0.25)' : 'var(--shadow-card)',
          }}
        >
          <div>
            <div className="text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-saffron)' }}>
              {plan.name}
            </div>
            <div className="font-mono-tabular mt-2 text-2xl font-extrabold sm:text-3xl" style={{ color: 'var(--ink-primary)' }}>
              {plan.price}
            </div>
            <div className="mt-1 text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
              {plan.sub}
            </div>
            <div className="mt-5 grid gap-2.5">
              {plan.features.map((f) => (
                <div key={f} className="flex items-start gap-2 text-xs font-semibold" style={{ color: 'var(--ink-secondary)' }}>
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
                  {f}
                </div>
              ))}
            </div>
          </div>

          <Link
            to={plan.to}
            className="mt-6 inline-flex items-center justify-center rounded-full px-5 py-2.5 text-xs font-bold no-underline"
            style={{
              background: plan.highlight ? 'var(--brand-saffron)' : 'var(--bg-subtle)',
              color: plan.highlight ? '#FFFFFF' : 'var(--ink-primary)',
            }}
          >
            {plan.cta} →
          </Link>
        </div>
      ))}
    </div>

    <SavingsCalculator showPlanCta={false} />
    <OpdApiPricingSection />
  </div>
);
