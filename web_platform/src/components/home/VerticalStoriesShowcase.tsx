import React from 'react';
import { motion } from 'framer-motion';
import { ArrowRight, Glasses, ShieldCheck } from 'lucide-react';

interface VerticalStoriesShowcaseProps {
  onNavigate: (path: string) => void;
}

const STORIES = [
  {
    id: 'opd',
    badge: 'HEALTHCARE OPD · DPDP 0 B',
    title: 'Hospital OPD Counter',
    caption: 'Doctor speaks Hindi or Tamil; senior patient hears 24 kHz instructions + scanned Rx bounding-box summary.',
    route: '/products/document-ai',
    cta: 'Open OPD Document Studio',
    accent: '#059669',
  },
  {
    id: 'freight',
    badge: 'LOGISTICS CORRIDOR · INT8',
    title: 'Inter-State Freight Highway',
    caption: 'Driver & weighbridge officer converse across Punjabi, Hindi, Telugu & Tamil completely offline in low-signal belts.',
    route: '/products/edge',
    cta: 'Inspect Offline Edge Packs',
    accent: '#F26419',
  },
  {
    id: 'rail',
    badge: 'TRANSIT DESK · < 500 MS',
    title: 'Railway Station Helpdesk',
    caption: 'Dual-screen 180° Face-to-Face Counter Mode confirms Kanpur–Chennai PNR itineraries with phonetic Indian normalization.',
    route: '/products/speech-to-speech',
    cta: 'Launch Counter S2S',
    accent: '#2563EB',
  },
  {
    id: 'bank',
    badge: 'BFSI & DND · ISO 27001',
    title: 'Rural Banking Kiosk',
    caption: 'TRAI 09:00–21:00 IST guarded Voice Agents handle EMI reminders & Aadhaar Verhoeff redaction automatically.',
    route: '/products/voice-agents',
    cta: 'Open Voice Agent Studio',
    accent: '#F26419',
  },
];

const VerticalSvgScene: React.FC<{ id: string; accent: string }> = ({ id, accent }) => {
  if (id === 'opd') {
    return (
      <svg viewBox="0 0 180 78" className="h-20 w-full" aria-hidden="true">
        <rect x="8" y="10" width="66" height="58" rx="10" fill="currentColor" fillOpacity="0.06" stroke={accent} strokeWidth="1.5" />
        <path d="M41 24V44M31 34H51" stroke={accent} strokeWidth="3.2" strokeLinecap="round" />
        <rect x="88" y="18" width="82" height="42" rx="10" fill="currentColor" fillOpacity="0.05" stroke="currentColor" strokeOpacity="0.2" />
        <path d="M98 32H154M98 44H136" stroke={accent} strokeWidth="2.4" strokeLinecap="round" />
      </svg>
    );
  }
  if (id === 'freight') {
    return (
      <svg viewBox="0 0 180 78" className="h-20 w-full" aria-hidden="true">
        <rect x="14" y="20" width="96" height="36" rx="8" fill="currentColor" fillOpacity="0.06" stroke={accent} strokeWidth="1.5" />
        <path d="M110 28H146L160 40V56H110V28Z" fill={accent} fillOpacity="0.16" stroke={accent} strokeWidth="1.5" />
        <circle cx="42" cy="58" r="8" fill="#0E172E" stroke={accent} strokeWidth="2" />
        <circle cx="136" cy="58" r="8" fill="#0E172E" stroke={accent} strokeWidth="2" />
        <path d="M26 38H88" stroke={accent} strokeWidth="2.2" strokeLinecap="round" strokeDasharray="5 4" />
      </svg>
    );
  }
  if (id === 'rail') {
    return (
      <svg viewBox="0 0 180 78" className="h-20 w-full" aria-hidden="true">
        <rect x="18" y="14" width="144" height="38" rx="12" fill="currentColor" fillOpacity="0.06" stroke={accent} strokeWidth="1.5" />
        <rect x="30" y="22" width="38" height="16" rx="4" fill={accent} fillOpacity="0.22" />
        <rect x="76" y="22" width="38" height="16" rx="4" fill={accent} fillOpacity="0.22" />
        <rect x="122" y="22" width="28" height="16" rx="4" fill="#10B981" fillOpacity="0.28" />
        <path d="M12 62H168" stroke={accent} strokeWidth="2.4" strokeLinecap="round" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 180 78" className="h-20 w-full" aria-hidden="true">
      <path d="M22 28L90 10L158 28H22Z" fill={accent} fillOpacity="0.15" stroke={accent} strokeWidth="1.5" />
      <rect x="36" y="28" width="14" height="30" rx="2" fill="currentColor" fillOpacity="0.12" />
      <rect x="83" y="28" width="14" height="30" rx="2" fill={accent} fillOpacity="0.25" />
      <rect x="130" y="28" width="14" height="30" rx="2" fill="currentColor" fillOpacity="0.12" />
      <path d="M18 62H162" stroke={accent} strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  );
};

export const VerticalStoriesShowcase: React.FC<VerticalStoriesShowcaseProps> = ({ onNavigate }) => (
  <section id="vertical-stories" className="mx-auto max-w-6xl scroll-mt-24 px-4 py-10 sm:px-6 lg:px-8">
    <div className="mx-auto mb-9 max-w-2xl text-center">
      <span className="text-xs font-extrabold uppercase tracking-[0.14em] text-[#F26419]">
        Sovereign Indian Field Deployments
      </span>
      <h2 className="mt-2 font-['Instrument_Serif',Georgia,serif] text-3xl font-normal text-[#0E172E] sm:text-4xl dark:text-white">
        Warm Duotone Scenes Engineered for Real Counters &amp; Corridors
      </h2>
    </div>

    <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-4">
      {STORIES.map((story) => (
        <motion.div
          key={story.id}
          whileHover={{ y: -3 }}
          onClick={() => onNavigate(story.route)}
          className="group cursor-pointer rounded-3xl border border-slate-900/10 bg-white/90 p-5 shadow-sm backdrop-blur-md transition hover:border-[#F26419]/50 dark:border-slate-800 dark:bg-[#0D152C]/85"
        >
          <div className="mb-3 rounded-2xl border border-slate-900/8 bg-[#FAF8F4] p-3 text-slate-700 dark:border-slate-800 dark:bg-slate-950/70 dark:text-slate-300">
            <VerticalSvgScene id={story.id} accent={story.accent} />
          </div>
          <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#F26419]">
            {story.badge}
          </div>
          <h3 className="mt-1 text-base font-extrabold text-[#0E172E] dark:text-white">{story.title}</h3>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600 dark:text-slate-300">{story.caption}</p>
          <span className="mt-3 inline-flex items-center gap-1 text-xs font-bold text-[#F26419] group-hover:underline">
            {story.cta} <ArrowRight className="h-3.5 w-3.5" />
          </span>
        </motion.div>
      ))}
    </div>

    {/* Smart AI Frame & Quantum Mind Network Enterprise Synergy Strip */}
    <div className="mt-6 flex flex-wrap items-center justify-between gap-4 rounded-3xl border border-slate-900/10 bg-white/90 p-6 shadow-sm backdrop-blur-md dark:border-slate-800 dark:bg-[#0D152C]/85">
      <div className="max-w-3xl">
        <div className="flex items-center gap-2 font-mono text-xs font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
          <Glasses className="h-4 w-4 text-[#F26419]" />
          <span>Quantum Mind Network Hardware Synergy · India &amp; Russia R&amp;D</span>
        </div>
        <h3 className="mt-1 text-lg font-extrabold text-[#0E172E] dark:text-white">
          Powering Smart AI Frame (Q-Translate AI · 22 Languages) &amp; ISO 27001 / NIST AI RMF Systems
        </h3>
        <p className="mt-1 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
          VaaniSetu’s own sub-500ms S2S and Document AI runtime bridges web browsers, offline mobile packs, and next-generation{' '}
          <strong>Q-AR Nexus</strong> smart glasses built by Quantum Mind Network across 140+ global target markets.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          onClick={() => onNavigate('/products/smart-frame')}
          className="inline-flex items-center gap-2 rounded-full bg-[#F26419] px-5 py-2.5 text-xs font-bold text-white transition hover:bg-[#d9520e]"
        >
          <Glasses className="h-4 w-4" />
          Launch Smart AI Frame AR HUD →
        </button>
        <a
          href="https://www.quantummindnetwork.com"
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-2 rounded-full border border-slate-900/15 bg-[#FAF8F4] px-5 py-2.5 text-xs font-bold text-[#0E172E] no-underline transition hover:border-[#F26419] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
        >
          <ShieldCheck className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
          Explore Quantum Mind Network
        </a>
      </div>
    </div>
  </section>
);
