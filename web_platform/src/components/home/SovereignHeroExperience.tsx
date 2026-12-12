import React, { useMemo } from 'react';
import { motion } from 'framer-motion';
import { ArrowRight, Mic, ShieldCheck, Sparkles, Square, Volume2 } from 'lucide-react';
import AcousticBridgeCanvas, { AcousticVisualState } from '../three/AcousticBridgeCanvas';

interface SovereignHeroProps {
  visualState: AcousticVisualState;
  audioLevel: number;
  enable3D: boolean;
  isListening: boolean;
  targetLang: string;
  liveRttMs: number | null;
  liveConnected: boolean;
  onToggleMic: () => void;
  onChangeTargetLang: (lang: string) => void;
  onNavigate: (path: string) => void;
}

const HERO_LANGS = [
  { code: 'ta', label: 'தமிழ் · Tamil' },
  { code: 'hi', label: 'हिन्दी · Hindi' },
  { code: 'te', label: 'తెలుగు · Telugu' },
  { code: 'bn', label: 'বাংলা · Bengali' },
  { code: 'mr', label: 'मराठी · Marathi' },
  { code: 'kn', label: 'ಕನ್ನಡ · Kannada' },
  { code: 'ml', label: 'മലയാളം · Malayalam' },
  { code: 'gu', label: 'ગુજરાતી · Gujarati' },
  { code: 'en', label: 'English (India)' },
];

const INDIC_SCRIPTS_MARQUEE = [
  'हिन्दी', 'தமிழ்', 'తెలుగు', 'বাংলা', 'मराठी', 'ಕನ್ನಡ', 'മലയാളം',
  'ગુજરાતી', 'ਪੰਜਾਬੀ', 'ଓଡ଼ିଆ', 'অসমীয়া', 'اردو', 'کٲشُر', 'মৈতৈলোন্',
  'संस्कृतम्', 'नेपाली', 'कोंकणी', 'मैथिली', 'डोगरी', 'बर’', 'ᱥᱟᱱᱛᱟᱲᱤ', 'سنڌي',
];

export const SovereignHeroExperience: React.FC<SovereignHeroProps> = ({
  visualState,
  audioLevel,
  enable3D,
  isListening,
  targetLang,
  liveRttMs,
  liveConnected,
  onToggleMic,
  onChangeTargetLang,
  onNavigate,
}) => {
  const fftBars = useMemo(() => [0.35, 0.72, 1.0, 0.65, 0.88, 0.48], []);

  return (
    <section className="home-ambient relative overflow-x-clip pt-12 pb-16 sm:pt-16 lg:pt-20">
      {/* Full-bleed Luminous Skylight Mesh Aura */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 -top-24 h-[560px] opacity-90 dark:opacity-60"
        style={{
          background:
            'radial-gradient(62% 72% at 50% 0%, rgba(242,100,25,0.34) 0%, rgba(251,146,60,0.16) 38%, rgba(99,102,241,0.16) 66%, transparent 82%)',
          filter: 'blur(36px)',
        }}
      />

      <div className="relative z-10 mx-auto max-w-6xl px-4 text-center sm:px-6 lg:px-8">
        {/* Bespoke Indian Sovereign Filigree Ornament */}
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45 }}
          className="mb-5 flex flex-col items-center gap-2.5"
        >
          <svg width="132" height="22" viewBox="0 0 132 22" fill="none" aria-hidden="true" className="text-[#F26419]">
            <path d="M6 11H44M88 11H126" stroke="currentColor" strokeOpacity="0.45" strokeWidth="1.2" strokeLinecap="round" />
            <path d="M50 15C55 5 77 5 82 15" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
            <path d="M57 15C60 9 72 9 75 15" stroke="#2563EB" strokeWidth="1.7" strokeLinecap="round" />
            <circle cx="66" cy="5.5" r="2.2" fill="#10B981" />
          </svg>
          <span className="inline-flex items-center gap-2 rounded-full border border-slate-900/10 bg-white/80 px-4 py-1.5 text-xs font-semibold tracking-wide text-slate-700 shadow-sm backdrop-blur-md dark:border-slate-700/60 dark:bg-slate-900/75 dark:text-slate-200">
            <Sparkles className="h-3.5 w-3.5 text-[#F26419]" />
            <span>वाणीसेतु · Quantum Mind Network · 100% Own Sovereign Models · v2.8</span>
          </span>
        </motion.div>

        {/* Oversized Editorial Instrument Serif Display Headline */}
        <motion.h1
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.05 }}
          className="mx-auto max-w-4xl font-['Instrument_Serif',Georgia,serif] text-[clamp(2.9rem,6.4vw,5.4rem)] font-normal leading-[1.02] tracking-[-0.025em] text-[#0E172E] dark:text-slate-50"
        >
          Sovereign Voice &amp; Document AI{' '}
          <span className="bg-gradient-to-r from-[#F26419] via-[#2563EB] to-[#059669] bg-clip-text italic text-transparent">
            Built for All of India.
          </span>
        </motion.h1>

        <motion.p
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.12 }}
          className="mx-auto mt-5 max-w-2xl text-base leading-relaxed text-slate-600 sm:text-lg dark:text-slate-300"
        >
          Sub-500ms Speech-to-Speech across all{' '}
          <strong className="font-semibold text-slate-900 dark:text-white">22 scheduled Indian languages + English</strong>,
          5-pillar Document AI with bounding-box grounding, TRAI-guarded Voice Agents, and zero-COGS offline mobile packs.
        </motion.p>

        {/* Primary Calm CTA Row */}
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, delay: 0.18 }}
          className="mt-8 flex flex-wrap items-center justify-center gap-3.5"
        >
          <button
            type="button"
            onClick={() => onNavigate('/products/speech-to-speech')}
            className="inline-flex items-center gap-2 rounded-full bg-[#0E172E] px-7 py-3.5 text-sm font-bold text-white shadow-lg shadow-slate-900/15 transition hover:-translate-y-0.5 hover:bg-slate-800 dark:bg-[#F26419] dark:hover:bg-[#d9520e]"
          >
            Start Building Free
            <ArrowRight className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => onNavigate('/products/document-ai')}
            className="inline-flex items-center gap-2 rounded-full border border-slate-900/15 bg-white/85 px-7 py-3.5 text-sm font-semibold text-slate-900 backdrop-blur-md transition hover:-translate-y-0.5 hover:border-[#F26419] hover:text-[#F26419] dark:border-slate-700 dark:bg-slate-900/75 dark:text-slate-100"
          >
            Explore 5-Pillar Document AI
          </button>
        </motion.div>
      </div>

      {/* Full-Bleed Kinetic Flowing Ribbon Stage + Floating Interactive Voice Capsule */}
      <div className="relative mt-8 flex h-[240px] w-full items-center justify-center sm:h-[268px]">
        <AcousticBridgeCanvas
          variant="hero"
          visualState={visualState}
          audioLevel={audioLevel}
          enable3D={enable3D}
          height={252}
          className="pointer-events-none absolute inset-0 h-full w-full"
        />

        <motion.div
          initial={{ opacity: 0, scale: 0.96 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.55, delay: 0.22 }}
          className="relative z-10 mx-4 flex flex-wrap items-center justify-center gap-3.5 rounded-[36px] border border-slate-900/12 bg-white/95 p-2.5 pr-4 shadow-[0_24px_64px_-16px_rgba(14,23,46,0.22)] backdrop-blur-xl sm:flex-nowrap sm:rounded-full dark:border-slate-700/80 dark:bg-[#0D152C]/92 dark:shadow-[0_24px_64px_-16px_rgba(0,0,0,0.75)]"
        >
          <button
            type="button"
            onClick={onToggleMic}
            aria-label={isListening ? 'Stop live voice capture' : 'Talk to VaaniSetu live'}
            className={`relative grid h-14 w-14 shrink-0 place-items-center rounded-full text-white transition active:scale-95 ${
              isListening
                ? 'bg-gradient-to-tr from-[#F26419] to-rose-600 shadow-[0_0_0_6px_rgba(242,100,25,0.28)]'
                : 'bg-gradient-to-tr from-[#0E172E] via-[#1E3A8A] to-[#F26419] shadow-[0_0_0_4px_rgba(242,100,25,0.14)] hover:scale-105'
            }`}
          >
            {isListening ? <Square className="h-5 w-5 fill-current" /> : <Mic className="h-6 w-6" />}
          </button>

          <div className="min-w-[190px] text-left">
            <div className="flex items-center gap-2 text-sm font-bold text-[#0E172E] dark:text-white">
              <span>{isListening ? 'Listening Live...' : 'Talk to VaaniSetu Live'}</span>
              <span className="inline-flex h-4 items-end gap-0.5" aria-hidden="true">
                {fftBars.map((scale, i) => (
                  <span
                    key={i}
                    className="w-[3px] rounded-full bg-[#F26419] transition-all duration-100"
                    style={{
                      height: `${Math.max(4, Math.round((isListening ? 4 + audioLevel * 14 : 6) * scale))}px`,
                    }}
                  />
                ))}
              </span>
            </div>
            <div className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
              <Volume2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              <span>
                {liveConnected
                  ? `Own GPU Live (${liveRttMs ?? 68} ms) · Speak any Indian tongue`
                  : 'Speak in any Indian language · Auto-LID → 24 kHz Voice'}
              </span>
            </div>
          </div>

          <select
            aria-label="Select output speech language"
            value={targetLang}
            onChange={(e) => onChangeTargetLang(e.target.value)}
            className="rounded-full border border-slate-900/10 bg-[#F4F0E8] px-3.5 py-2 text-xs font-semibold text-slate-900 outline-none focus:border-[#F26419] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
          >
            {HERO_LANGS.map((l) => (
              <option key={l.code} value={l.code}>
                Hear: {l.label}
              </option>
            ))}
          </select>
        </motion.div>
      </div>

      {/* 22-Language Sovereign Script Ribbon + Single-Row Enterprise Proof */}
      <div className="mx-auto mt-4 max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="scrollbar-none flex items-center justify-center gap-3 overflow-x-auto py-2 text-xs font-semibold text-slate-500 dark:text-slate-400">
          {INDIC_SCRIPTS_MARQUEE.slice(0, 14).map((script) => (
            <span
              key={script}
              className="shrink-0 rounded-full border border-slate-900/8 bg-white/70 px-3 py-1 dark:border-slate-800 dark:bg-slate-900/60"
            >
              {script}
            </span>
          ))}
        </div>

        <div
          data-testid="home-trust-strip"
          className="mt-5 flex flex-wrap items-center justify-center gap-2.5 text-xs font-semibold text-slate-700 dark:text-slate-300"
        >
          {[
            '396 ms Uncached S2S TTFA',
            'DPDP Act · 0 B Disk Storage',
            'All 22 Indian Languages + EN',
            'MIT / Apache-2.0 Commercial Track',
            'TRAI 09:00–21:00 IST DND Guard',
          ].map((badge) => (
            <span
              key={badge}
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-900/10 bg-white/85 px-3.5 py-1.5 shadow-sm dark:border-slate-800 dark:bg-slate-900/75"
            >
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              {badge}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
};
