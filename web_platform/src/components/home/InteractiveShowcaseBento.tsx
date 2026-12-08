import React, { useState } from 'react';
import { motion } from 'framer-motion';
import { ArrowUpRight, AudioLines, FileSearch, PhoneCall, Sparkles, Terminal, WifiOff } from 'lucide-react';

interface InteractiveShowcaseBentoProps {
  onNavigate: (path: string) => void;
}

export const InteractiveShowcaseBento: React.FC<InteractiveShowcaseBentoProps> = ({ onNavigate }) => {
  const [airplaneMode, setAirplaneMode] = useState(true);

  return (
    <section id="suite" className="scroll-mt-24 mx-auto max-w-6xl px-4 py-16 sm:px-6 lg:px-8">
      <div className="mx-auto mb-12 max-w-2xl text-center">
        <span className="text-xs font-extrabold uppercase tracking-[0.14em] text-[#F26419]">
          Unified Sovereign Platform
        </span>
        <h2 className="mt-2 font-['Instrument_Serif',Georgia,serif] text-4xl font-normal tracking-tight text-[#0E172E] sm:text-5xl dark:text-white">
          Sarvam’s Depth + Bolna’s Scale.{' '}
          <span className="italic text-[#2563EB] dark:text-sky-400">100% Own Models.</span>
        </h2>
        <p className="mt-3 text-base text-slate-600 dark:text-slate-300">
          Every workflow runs natively on VaaniSetu GPU or offline edge packs—zero third-party API proxies, zero raw audio persistence.
        </p>
      </div>

      {/* Asymmetric Luxury Bento Grid (12-col desktop, 1-col mobile) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Card 1: Real-Time S2S (7 cols) */}
        <motion.div
          whileHover={{ y: -4 }}
          onClick={() => onNavigate('/products/speech-to-speech')}
          className="group cursor-pointer rounded-3xl border border-slate-900/10 bg-white/90 p-6 shadow-sm backdrop-blur-md transition hover:border-[#F26419]/50 lg:col-span-7 dark:border-slate-800 dark:bg-[#0D152C]/85"
        >
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-[#F26419]/12 px-2.5 py-1 font-mono text-xs font-bold text-[#F26419]">
              <AudioLines className="h-3.5 w-3.5" /> 396 ms UNCACHED · 22 LANGS
            </span>
            <ArrowUpRight className="h-5 w-5 text-slate-400 transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-[#F26419]" />
          </div>
          <h3 className="mt-4 text-xl font-bold text-[#0E172E] dark:text-white">
            Real-Time Speech-to-Speech Hub
          </h3>
          <p className="mt-1.5 text-sm text-slate-600 dark:text-slate-300">
            Dual-hypothesis EN↔Indic Auto-LID, 5 ASR modes, 180° Face-to-Face Counter Mode, and clause-streamed 24 kHz TTS.
          </p>

          {/* Animated Live Micro-Stream */}
          <div className="mt-5 grid grid-cols-1 gap-3 rounded-2xl border border-slate-900/8 bg-[#FAF8F4] p-4 sm:grid-cols-2 dark:border-slate-800 dark:bg-slate-950/70">
            <div>
              <div className="font-mono text-[11px] font-semibold uppercase text-slate-500">Heard · Hindi (Auto-LID)</div>
              <p className="mt-1 text-sm font-medium text-slate-800 dark:text-slate-200">
                “कृपया मेरा अपॉइंटमेंट कल सुबह 10 बजे कन्फर्म कीजिए।”
              </p>
            </div>
            <div className="border-t border-slate-200 pt-3 sm:border-t-0 sm:border-l sm:pt-0 sm:pl-4 dark:border-slate-800">
              <div className="font-mono text-[11px] font-semibold uppercase text-emerald-600 dark:text-emerald-400">
                Speaking · Tamil (24 kHz)
              </div>
              <p className="mt-1 text-sm font-bold text-[#0E172E] dark:text-white">
                “நாளை காலை 10 மணிக்கு எனது மருத்துவ சந்திப்பை உறுதிப்படுத்தவும்.”
              </p>
            </div>
          </div>
        </motion.div>

        {/* Card 2: 5-Pillar Document AI (5 cols) */}
        <motion.div
          whileHover={{ y: -4 }}
          onClick={() => onNavigate('/products/document-ai')}
          className="group cursor-pointer rounded-3xl border border-slate-900/10 bg-white/90 p-6 shadow-sm backdrop-blur-md transition hover:border-emerald-500/50 lg:col-span-5 dark:border-slate-800 dark:bg-[#0D152C]/85"
        >
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500/12 px-2.5 py-1 font-mono text-xs font-bold text-emerald-700 dark:text-emerald-400">
              <FileSearch className="h-3.5 w-3.5" /> 5 PILLARS · VAANI-VISION™
            </span>
            <ArrowUpRight className="h-5 w-5 text-slate-400 transition group-hover:text-emerald-500" />
          </div>
          <h3 className="mt-4 text-xl font-bold text-[#0E172E] dark:text-white">
            Document AI + Bounding Boxes
          </h3>
          <p className="mt-1.5 text-sm text-slate-600 dark:text-slate-300">
            Parse, Extract, Classify, Split &amp; Read Aloud blurry prescriptions, IDs, and GST invoices with 0 B disk retention.
          </p>

          {/* Animated Scanning BBox Preview */}
          <div className="relative mt-5 overflow-hidden rounded-2xl border border-slate-900/8 bg-[#FAF8F4] p-4 font-mono text-xs dark:border-slate-800 dark:bg-slate-950/70">
            <motion.div
              animate={{ y: [0, 74, 0] }}
              transition={{ duration: 3.6, repeat: Infinity, ease: 'easeInOut' }}
              className="pointer-events-none absolute inset-x-0 top-2 h-0.5 bg-gradient-to-r from-transparent via-[#F26419] to-transparent opacity-80"
            />
            <div className="rounded-md border border-[#F26419]/60 bg-[#F26419]/10 px-2.5 py-1.5 text-slate-900 dark:text-slate-100">
              Rx: Paracetamol 500mg · <span className="text-emerald-600 dark:text-emerald-400">97% bbox</span>
            </div>
            <div className="mt-2 rounded-md border border-blue-500/40 bg-blue-500/8 px-2.5 py-1.5 text-slate-700 dark:text-slate-300">
              PII: [REDACTED_PHONE] · <span className="text-emerald-600 dark:text-emerald-400">Verhoeff ✓</span>
            </div>
          </div>
        </motion.div>

        {/* Card 3: Voice Agent Studio (6 cols) */}
        <motion.div
          whileHover={{ y: -4 }}
          onClick={() => onNavigate('/products/voice-agents')}
          className="group cursor-pointer rounded-3xl border border-slate-900/10 bg-white/90 p-6 shadow-sm backdrop-blur-md transition hover:border-blue-500/50 lg:col-span-6 dark:border-slate-800 dark:bg-[#0D152C]/85"
        >
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-blue-500/12 px-2.5 py-1 font-mono text-xs font-bold text-blue-700 dark:text-sky-400">
              <PhoneCall className="h-3.5 w-3.5" /> GRAPH BUILDER · TRAI DND
            </span>
            <ArrowUpRight className="h-5 w-5 text-slate-400 transition group-hover:text-blue-500" />
          </div>
          <h3 className="mt-4 text-xl font-bold text-[#0E172E] dark:text-white">
            Bolna-Parity+ Voice Agent Studio
          </h3>
          <p className="mt-1.5 text-sm text-slate-600 dark:text-slate-300">
            Visual node-edge flows, instant VAD barge-in, Twilio/Exotel/Plivo/SIP campaigns, and turn-by-turn latency waterfalls.
          </p>
          <div className="mt-5 flex flex-wrap items-center gap-2 font-mono text-xs">
            <span className="rounded-full bg-emerald-500/15 px-3 py-1 font-semibold text-emerald-700 dark:text-emerald-400">
              ● Disclosure
            </span>
            <span className="text-slate-400">→</span>
            <span className="rounded-full bg-[#F26419]/15 px-3 py-1 font-semibold text-[#F26419]">
              ● EMR Slot Lookup
            </span>
            <span className="text-slate-400">→</span>
            <span className="rounded-full bg-blue-500/15 px-3 py-1 font-semibold text-blue-700 dark:text-sky-400">
              ● Token #14 Booked
            </span>
          </div>
        </motion.div>

        {/* Card 4: Zero-COGS Offline Edge (6 cols) */}
        <motion.div
          whileHover={{ y: -4 }}
          className="rounded-3xl border border-slate-900/10 bg-white/90 p-6 shadow-sm backdrop-blur-md transition hover:border-emerald-500/50 lg:col-span-6 dark:border-slate-800 dark:bg-[#0D152C]/85"
        >
          <div className="flex items-center justify-between gap-3">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500/12 px-2.5 py-1 font-mono text-xs font-bold text-emerald-700 dark:text-emerald-400">
              <WifiOff className="h-3.5 w-3.5" /> ₹0 CLOUD COGS · 17 VERIFIED PACKS
            </span>
            <button
              type="button"
              onClick={() => setAirplaneMode((v) => !v)}
              className={`rounded-full px-3 py-1 text-xs font-bold transition ${
                airplaneMode
                  ? 'bg-emerald-600 text-white'
                  : 'bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300'
              }`}
            >
              {airplaneMode ? '✈ Airplane Mode: ON' : '☁ Hybrid Cloud'}
            </button>
          </div>
          <h3
            onClick={() => onNavigate('/products/edge')}
            className="mt-4 cursor-pointer text-xl font-bold text-[#0E172E] hover:text-[#F26419] dark:text-white"
          >
            Offline Edge SDK &amp; Mobile Packs
          </h3>
          <p className="mt-1.5 text-sm text-slate-600 dark:text-slate-300">
            {airplaneMode
              ? 'Running 100% on-device: 0.00% INT8 accuracy drop · 0.17–0.26 CPU RTF (4–6× real-time) · ₹0 server cost.'
              : 'Bursting to VaaniSetu Sovereign GPU / Scale-to-Zero L4 for full 22-language flagship fidelity.'}
          </p>
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs font-semibold">
            <span className="font-mono text-emerald-600 dark:text-emerald-400">
              SHA-256 Verified · Android APK + iOS IPA
            </span>
            <button
              type="button"
              onClick={() => onNavigate('/products/edge')}
              className="text-[#F26419] hover:underline"
            >
              Inspect Packs →
            </button>
          </div>
        </motion.div>

        {/* Card 5 & 6 Secondary Studio Capsules */}
        <motion.div
          whileHover={{ y: -3 }}
          onClick={() => onNavigate('/products/content-studio')}
          className="group cursor-pointer rounded-3xl border border-slate-900/10 bg-white/90 p-5 shadow-sm backdrop-blur-md transition hover:border-[#F26419]/50 lg:col-span-6 dark:border-slate-800 dark:bg-[#0D152C]/85"
        >
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-[#F26419]/12 px-2.5 py-1 font-mono text-xs font-bold text-[#F26419]">
              <Sparkles className="h-3.5 w-3.5" /> DUBBING · VOICES · CONSENT CLONE
            </span>
            <ArrowUpRight className="h-4 w-4 text-slate-400 group-hover:text-[#F26419]" />
          </div>
          <div className="mt-3 text-lg font-bold text-[#0E172E] dark:text-white">Content Studio &amp; Playground</div>
          <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
            23-language neural voice library with Pace/Pitch sliders, line-by-line Dubbing &amp; DPDP-consented Cloning.
          </p>
        </motion.div>

        <motion.div
          whileHover={{ y: -3 }}
          onClick={() => onNavigate('/developers')}
          className="group cursor-pointer rounded-3xl border border-slate-900/10 bg-white/90 p-5 shadow-sm backdrop-blur-md transition hover:border-blue-500/50 lg:col-span-6 dark:border-slate-800 dark:bg-[#0D152C]/85"
        >
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-blue-500/12 px-2.5 py-1 font-mono text-xs font-bold text-blue-700 dark:text-sky-400">
              <Terminal className="h-3.5 w-3.5" /> 11 MCP TOOLS · 22-GATE HARNESS
            </span>
            <ArrowUpRight className="h-4 w-4 text-slate-400 group-hover:text-blue-500" />
          </div>
          <div className="mt-3 text-lg font-bold text-[#0E172E] dark:text-white">Developers &amp; vaanisetu-mcp</div>
          <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
            Zero-dependency Node.js MCP server (npx vaanisetu-mcp), versioned REST/WebSocket APIs &amp; Model Registry.
          </p>
        </motion.div>
      </div>
    </section>
  );
};
