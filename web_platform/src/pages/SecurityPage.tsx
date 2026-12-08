import React from 'react';
import { Lock, Server, ShieldCheck } from 'lucide-react';

const PILLARS = [
  {
    Icon: Lock,
    badge: 'INDIA DPDP ACT 2023',
    title: '0 Bytes Server Disk Audio & Document Policy',
    body: 'Every audio stream, uploaded document, and bounding-box preview runs purely in transient RAM. Sensitive Indian identifiers (Aadhaar Verhoeff 12-digit, PAN, UPI VPA, phone numbers) are deterministically masked before logs or optional opt-in JSON/CSV outputs.',
  },
  {
    Icon: ShieldCheck,
    badge: 'STRICT COMMERCIAL-CLEAN IP & CSP',
    title: 'Runtime License Circuit Breaker + Zero-CDN Security',
    body: 'validate_model_license() blocks CC-BY-NC checkpoints automatically under commercial_clean mode—enforcing pure MIT & Apache-2.0 execution. Web builds bundle Three.js, React, and @fontsource fonts under strict script-src \'self\', X-Frame-Options: DENY, COEP, and Origin guards.',
  },
  {
    Icon: Server,
    badge: 'AIR-GAPPED L4 DOCKER + SQLITE WAL',
    title: 'TRAI 09:00–21:00 IST DND & On-Premises Sovereignty',
    body: 'Voice Agent campaigns block prohibited hours and DND flags programmatically. Deploy anywhere: offline mid-range Android/iOS, local Sovereign GPU nodes, Cloud Run L4 (min-instances=0), or air-gapped hospital/BFSI clusters with SQLite WAL metadata persistence.',
  },
];

export const SecurityPage: React.FC = () => (
  <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
    <div className="mb-8 max-w-3xl">
      <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
        Trust Center &amp; Sovereignty Architecture
      </span>
      <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
        Built for Healthcare, BFSI &amp; Government Compliance
      </h1>
    </div>

    <div className="grid gap-6 md:grid-cols-3">
      {PILLARS.map(({ Icon, badge, title, body }) => (
        <div key={title} className="vs-card p-6">
          <Icon className="mb-3 h-7 w-7" style={{ color: 'var(--brand-emerald)' }} />
          <div className="font-mono-tabular mb-2 text-[11px] font-bold" style={{ color: 'var(--brand-saffron)' }}>
            {badge}
          </div>
          <h2 className="text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            {title}
          </h2>
          <p className="mt-2.5 text-sm leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
            {body}
          </p>
        </div>
      ))}
    </div>

    <div
      id="quantum-mind-network"
      className="vs-card mt-8 flex scroll-mt-24 flex-wrap items-center justify-between gap-6 p-7"
    >
      <div className="max-w-3xl">
        <div className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-blue)' }}>
          ISO 27001 &amp; NIST AI RMF Compliant Systems · India &amp; Russia R&amp;D
        </div>
        <h2 className="mt-1 text-2xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
          Quantum Mind Network — Enterprise AI, Smart Glass &amp; Quantum Computing
        </h2>
        <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
          VaaniSetu (वाणीसेतु) is architected by <strong>Ankit Srivastava</strong> and engineered by{' '}
          <strong>Quantum Mind Network</strong> (Agentic AI, Generative AI, AI Vision, Smart AI Frame / Q-Translate AI,
          and Quantum Computing across 140+ global markets) under strict SSRF/XSS/Memory-DoS controls, constant-time API
          authentication (<code className="font-mono-tabular">hmac.compare_digest</code>), strict{' '}
          <code className="font-mono-tabular">script-src &apos;self&apos;</code> CSP, and zero external telemetry
          exfiltration.
        </p>
      </div>
      <div className="flex flex-col gap-2">
        <a
          href="https://www.quantummindnetwork.com"
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center justify-center rounded-full px-5 py-2.5 text-xs font-bold text-white no-underline"
          style={{ background: 'var(--brand-saffron)' }}
        >
          Visit quantummindnetwork.com →
        </a>
        <a
          href="mailto:ankit.srivastava@quantummindnetwork.com"
          className="font-mono-tabular text-center text-xs font-semibold no-underline hover:underline"
          style={{ color: 'var(--ink-muted)' }}
        >
          ankit.srivastava@quantummindnetwork.com
        </a>
      </div>
    </div>
  </div>
);
