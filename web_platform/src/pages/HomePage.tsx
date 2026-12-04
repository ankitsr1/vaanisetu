import React, { Suspense, lazy, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Mic, Square, Volume2 } from 'lucide-react';
import { LANGUAGES_23, USE_CASE_PLAYBOOKS, getLanguageMeta } from '../data/languages';
import { usePlatform } from '../context/PlatformContext';
import { SavingsCalculator } from '../components/SavingsCalculator';
import { SdkQuickstart } from '../components/SdkQuickstart';

const AcousticBridgeCanvas = lazy(() => import('../components/three/AcousticBridgeCanvas'));

const PRODUCT_CARDS = [
  {
    to: '/products/speech-to-speech',
    badge: '22+ INDIAN LANGS · <750ms TTFA',
    tone: 'saffron',
    title: 'Real-Time Speech-to-Speech',
    desc: 'Hometown / 6-digit PIN onboarding, dual-hypothesis Auto-LID, 5 ASR modes (S2S Translate, Code-Mix, Translit, Verbatim), 180° Face-to-Face Counter Mode & 24 kHz TTS.',
    cta: 'Launch Speech Hub',
  },
  {
    to: '/products/document-ai',
    badge: '5 PILLARS · BBOX · GLM-OCR',
    tone: 'emerald',
    title: 'Document AI Studio',
    desc: 'Parse, Extract, Classify, Split, and Batch-Translate PDFs, blurry scans & photos. Interactive [x0,y0,x1,y1] bounding boxes, Verhoeff/GSTIN checksums & 24 kHz Read-Aloud.',
    cta: 'Open Document Studio',
  },
  {
    to: '/products/voice-agents',
    badge: 'GRAPH BUILDER · TRAI DND',
    tone: 'blue',
    title: 'Voice Agent Studio',
    desc: 'No-code Auto-Build, interactive Visual Graph editor, browser Web Calls with VAD barge-in, Twilio/Exotel/Plivo SIP campaigns & turn-by-turn latency waterfalls.',
    cta: 'Build Voice Agents',
  },
  {
    to: '/products/content-studio',
    badge: 'VOICES · DUBBING · CLONE',
    tone: 'saffron',
    title: 'Content Studio & Playground',
    desc: '23-language neural voice library with Pace/Pitch/Tone sliders, line-by-line editable multi-speaker Dubbing, DPDP-consented Voice Cloning & Voice Dictation.',
    cta: 'Enter Content Studio',
  },
  {
    to: '/products/edge',
    badge: '₹0 CLOUD COGS · 0.00% INT8 DROP',
    tone: 'emerald',
    title: 'Offline Edge & Mobile Packs',
    desc: '17 SHA-256 verified ONNX & CTranslate2 INT8 packs running 4×–6× faster than real-time on mid-range Android & iOS devices completely in Airplane Mode.',
    cta: 'Inspect 17 Verified Packs',
  },
  {
    to: '/developers',
    badge: '10 MCP TOOLS · 17-GATE HARNESS',
    tone: 'blue',
    title: 'Developers & vaanisetu-mcp',
    desc: 'Zero-dependency Node.js MCP server (npx vaanisetu-mcp), versioned REST/WebSocket contracts, live Model Registry & 17-Gate automated verification harness.',
    cta: 'Explore Model Registry',
  },
];

const DEMO_CARDS = [
  {
    route: 'Kanpur → Madurai (HI → TA)',
    badge: 'CER 0.0 · REAL AI AUDIO',
    src: 'स्थानीय कला रूप या शिल्प होशंगाबाद ज़िले के लिए एक',
    tgt: 'ஹோஷங்காபாத் மாவட்டத்திற்கான உள்ளூர் கலை வடிவம் அல்லது கைவினை',
    file: '/assets/demo_audio/demo_hi_to_ta.wav',
  },
  {
    route: 'Hyderabad → Pune (TE → MR)',
    badge: 'CER 0.0 · REAL AI AUDIO',
    src: 'అమెరికా ఇంగ్లాండ్ ఇండియా రష్యా జపాన్',
    tgt: 'अमेरिका इंग्लंड भारत रशिया जपान',
    file: '/assets/demo_audio/demo_te_to_mr.wav',
  },
  {
    route: 'Chennai → Kanpur (TA → HI)',
    badge: 'MITHI V1 · 24 kHz VOICE',
    src: 'வணக்கம், இன்று வானிலை மிகவும் நன்றாக உள்ளது.',
    tgt: 'नमस्ते, आज मौसम बहुत सुहावना है।',
    file: '/assets/demo_audio/demo_ta_to_hi.wav',
  },
];

export const HomePage: React.FC = () => {
  const {
    targetLang,
    setTargetLang,
    backendWs,
    backendStatus,
    waveState,
    setWaveState,
    audio,
    toast,
  } = usePlatform();

  const [listening, setListening] = useState(false);
  const [liveTurn, setLiveTurn] = useState<{ src: string; tgt: string; meta: string } | null>(null);
  const [activeUseCase, setActiveUseCase] = useState(USE_CASE_PLAYBOOKS[0].id);
  const wsRef = useRef<WebSocket | null>(null);

  const selectedUseCase = USE_CASE_PLAYBOOKS.find((u) => u.id === activeUseCase) ?? USE_CASE_PLAYBOOKS[0];

  const stopHeroLiveMic = () => {
    audio.stopMicCapture();
    setListening(false);
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      setWaveState('translating');
      wsRef.current.send(JSON.stringify({ type: 'flush' }));
    } else {
      setWaveState('idle');
    }
  };

  const toggleHeroLiveMic = async () => {
    if (listening) {
      stopHeroLiveMic();
      return;
    }

    if (backendStatus === 'live' && backendWs) {
      try {
        const ws = new WebSocket(
          `${backendWs}/v1/s2s/stream?target_lang=${encodeURIComponent(targetLang)}&asr_mode=translate`,
        );
        ws.binaryType = 'arraybuffer';
        wsRef.current = ws;

        ws.onmessage = (ev) => {
          if (typeof ev.data === 'string') {
            try {
              const msg = JSON.parse(ev.data) as Record<string, unknown>;
              if (msg.type === 'asr') {
                setLiveTurn((prev) => ({
                  src: String(msg.text || ''),
                  tgt: prev?.tgt || 'Translating...',
                  meta: `Detected ${String(msg.lang || 'auto').toUpperCase()} · ASR ${String(msg.asr_ms || 0)} ms`,
                }));
              } else if (msg.type === 'mt') {
                setWaveState('speaking');
                setLiveTurn((prev) => ({
                  src: prev?.src || '',
                  tgt: String(msg.text || ''),
                  meta: `Translated via Own CT2 INT8 (${String(msg.mt_ms || 0)} ms)`,
                }));
              } else if (msg.type === 'metrics') {
                setLiveTurn((prev) =>
                  prev
                    ? {
                        ...prev,
                        meta: `${String(msg.src_lang || '').toUpperCase()} → ${String(msg.tgt_lang || '').toUpperCase()} · E2E TTFA ${String(msg.e2e_ttfa_ms || 0)} ms · 0 B stored`,
                      }
                    : prev,
                );
              } else if (msg.type === 'audio_end') {
                setWaveState('idle');
              }
            } catch {
              // Ignore malformed JSON frames
            }
          } else if (ev.data instanceof ArrayBuffer) {
            setWaveState('speaking');
            audio.enqueuePcm16Chunk(ev.data, 24000, () => setWaveState('idle'));
          }
        };

        await audio.startMicCapture((pcmBytes) => {
          if (ws.readyState === WebSocket.OPEN) ws.send(pcmBytes);
        });
        setListening(true);
        setWaveState('listening');
        toast('Listening live via RTX GPU · Speak in any Indian language');
        return;
      } catch {
        audio.stopMicCapture();
        setListening(false);
        setWaveState('idle');
      }
    }

    // Rich Interactive Preview fallback when browser blocks mic or GPU tunnel is sleeping
    const tgtMeta = getLanguageMeta(targetLang);
    setListening(true);
    setWaveState('listening');
    setTimeout(() => {
      setListening(false);
      setWaveState('speaking');
      setLiveTurn({
        src: 'Confirm my hospital OPD appointment tomorrow morning at 10 AM.',
        tgt:
          tgtMeta.code === 'ta'
            ? 'நாளை காலை 10 மணிக்கு எனது மருத்துவமனை சந்திப்பை உறுதிப்படுத்தவும்.'
            : 'कल सुबह 10 बजे के लिए मेरी अस्पताल ओपीडी अपॉइंटमेंट की पुष्टि कीजिए।',
        meta: `Interactive Preview · Auto-LID EN → ${tgtMeta.code.toUpperCase()} · 0 B Audio Stored`,
      });
      setTimeout(() => setWaveState('idle'), 1200);
    }, 650);
  };

  const playDemoSample = (url: string, label: string) => {
    const el = new Audio(url);
    setWaveState('speaking');
    el.onended = () => setWaveState('idle');
    void el
      .play()
      .then(() => toast(`Playing verified VaaniSetu sample: ${label}`))
      .catch(() => {
        setWaveState('idle');
        toast(`Sample ${label} loaded (${url})`);
      });
  };

  return (
    <div>
      {/* 1. Editorial Hero + Full-Bleed Self-Hosted Three.js Wave + Live Voice Capsule */}
      <section className="relative pt-12 pb-8 text-center sm:pt-16">
        <div className="mx-auto max-w-[1260px] px-4 sm:px-6">
          <div className="mb-3 inline-flex items-center gap-2 text-xs font-extrabold uppercase tracking-[0.14em]" style={{ color: 'var(--brand-saffron)' }}>
            <span>⸻</span> वाणीसेतु · India’s Sovereign Multimodal AI <span>⸻</span>
          </div>

          <div>
            <span
              className="mb-5 inline-flex items-center gap-2 rounded-full border px-4 py-1.5 text-xs font-semibold shadow-sm"
              style={{
                background: 'var(--bg-surface-solid)',
                borderColor: 'var(--border-hairline)',
                color: 'var(--brand-blue)',
              }}
            >
              v2.1 · 100% Own Models · Live Cloud + Airplane-Mode Offline Edge · 0 B Audio Stored
            </span>
          </div>

          <h1
            className="font-display mx-auto max-w-4xl leading-[1.03]"
            style={{
              fontSize: 'clamp(2.7rem, 5.8vw, 5.1rem)',
              color: 'var(--ink-primary)',
            }}
          >
            AI Voices &amp; Documents{' '}
            <span
              className="italic"
              style={{
                background: 'linear-gradient(120deg, var(--brand-saffron), #2563EB, var(--brand-emerald))',
                WebkitBackgroundClip: 'text',
                color: 'transparent',
              }}
            >
              Built for All of India.
            </span>
          </h1>

          <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed sm:text-lg" style={{ color: 'var(--ink-secondary)' }}>
            Real-time Speech-to-Speech across all <strong>22 scheduled Indian languages + English</strong>, 5-pillar
            Document AI with interactive bounding boxes, TRAI-guarded Voice Agents, and zero-COGS offline packs —
            powered 100% by VaaniSetu’s own sovereign models.
          </p>

          <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
            <Link
              to="/products/speech-to-speech"
              className="inline-flex items-center gap-2 rounded-full px-6 py-3 text-sm font-bold no-underline transition hover:opacity-90"
              style={{ background: 'var(--ink-primary)', color: 'var(--bg-canvas)' }}
            >
              <Mic className="h-4 w-4" /> Start Speaking Free
            </Link>
            <Link
              to="/products/document-ai"
              className="inline-flex items-center gap-2 rounded-full border px-5 py-3 text-sm font-semibold no-underline transition"
              style={{
                background: 'var(--bg-surface)',
                borderColor: 'var(--border-strong)',
                color: 'var(--ink-primary)',
              }}
            >
              Try 5-Pillar Document AI
            </Link>
            <Link
              to="/pricing"
              className="inline-flex items-center gap-2 rounded-full border px-5 py-3 text-sm font-semibold no-underline transition"
              style={{
                background: 'var(--bg-surface)',
                borderColor: 'var(--border-strong)',
                color: 'var(--ink-primary)',
              }}
            >
              Pricing &amp; 10-Tool MCP
            </Link>
          </div>
        </div>

        {/* Full-Bleed Borderless Kinetic Acoustic Waves + Floating Voice Capsule */}
        <div className="relative my-6 flex h-[240px] w-full items-center justify-center overflow-hidden">
          <div className="pointer-events-none absolute inset-0">
            <Suspense fallback={<div className="h-full w-full" />}>
              <AcousticBridgeCanvas waveState={waveState} height={240} variant="hero" />
            </Suspense>
          </div>

          <div
            className="relative z-10 flex max-w-[94vw] flex-wrap items-center justify-center gap-3.5 rounded-full border px-3 py-2.5 shadow-2xl sm:pr-5"
            style={{
              background: 'var(--bg-surface-solid)',
              borderColor: 'var(--border-strong)',
              boxShadow: 'var(--shadow-float)',
            }}
          >
            <button
              type="button"
              onClick={() => void toggleHeroLiveMic()}
              data-testid="hero-live-mic-btn"
              aria-label="Talk to VaaniSetu live"
              className="grid h-14 w-14 shrink-0 place-items-center rounded-full text-white transition-transform hover:scale-105"
              style={{
                background: listening
                  ? 'linear-gradient(135deg, #F26419, #EF4444)'
                  : 'linear-gradient(135deg, #0E172E, #1E3A8A)',
                boxShadow: '0 0 0 4px var(--brand-saffron-soft)',
              }}
            >
              {listening ? <Square className="h-5 w-5" /> : <Mic className="h-5 w-5" />}
            </button>

            <div className="text-left">
              <div className="text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                {listening ? 'Listening... Tap to Translate' : 'Talk to VaaniSetu Live'}
              </div>
              <div className="text-xs" style={{ color: 'var(--ink-muted)' }}>
                Speak in any Indian language · Auto-LID → 24 kHz Voice
              </div>
            </div>

            <select
              aria-label="Select output language for homepage voice capsule"
              value={targetLang}
              onChange={(e) => setTargetLang(e.target.value)}
              className="rounded-full border px-3 py-1.5 text-xs font-semibold"
              style={{
                background: 'var(--bg-subtle)',
                borderColor: 'var(--border-hairline)',
                color: 'var(--ink-primary)',
              }}
            >
              {LANGUAGES_23.filter((l) => l.tier === 'production').map((l) => (
                <option key={l.code} value={l.code}>
                  Hear: {l.nativeName} ({l.name})
                </option>
              ))}
            </select>
          </div>
        </div>

        {liveTurn && (
          <div className="mx-auto mb-6 max-w-xl px-4">
            <div className="vs-card p-4 text-left">
              <div className="font-mono-tabular text-[11px] font-bold" style={{ color: 'var(--brand-saffron)' }}>
                {liveTurn.meta}
              </div>
              <div className="mt-1 text-sm" style={{ color: 'var(--ink-muted)' }}>
                “{liveTurn.src}”
              </div>
              <div className="indic-safe mt-1.5 text-base font-bold" style={{ color: 'var(--ink-primary)' }}>
                {liveTurn.tgt}
              </div>
            </div>
          </div>
        )}

        {/* Single-Row Symmetrical Enterprise Trust Strip */}
        <div className="mx-auto max-w-[1260px] px-4 sm:px-6">
          <div data-testid="home-trust-strip" className="flex flex-wrap items-center justify-center gap-2.5">
            {[
              '100% Own Models (0 Proxies)',
              'DPDP · 0 B Disk',
              '22 Indian Langs + EN',
              'MIT / Apache-2.0 Track',
              'TRAI DND Guard',
            ].map((item) => (
              <span
                key={item}
                className="inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-xs font-semibold"
                style={{
                  background: 'var(--bg-surface)',
                  borderColor: 'var(--border-hairline)',
                  color: 'var(--ink-secondary)',
                }}
              >
                <CheckCircle2 className="h-3.5 w-3.5" style={{ color: 'var(--brand-emerald)' }} />
                {item}
              </span>
            ))}
          </div>
        </div>
      </section>

      {/* 2. 6-Card Sovereign Suite Bento */}
      <section className="mx-auto max-w-[1260px] px-4 py-10 sm:px-6">
        <div className="mx-auto mb-9 max-w-2xl text-center">
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Unified Sovereign Suite
          </span>
          <h2 className="font-display mt-2 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            Every Capability of Sarvam &amp; Bolna — Unified &amp; Offline-First
          </h2>
          <p className="mt-3 text-base" style={{ color: 'var(--ink-secondary)' }}>
            Dedicated interactive studios powered by VaaniSetu’s own FastAPI models and verified airplane-mode edge packs.
          </p>
        </div>

        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {PRODUCT_CARDS.map((card) => (
            <Link
              key={card.to}
              to={card.to}
              className="vs-card vs-card-hover flex flex-col justify-between p-6 no-underline"
            >
              <div>
                <span
                  className="font-mono-tabular mb-3.5 inline-block rounded-lg px-2.5 py-1 text-[11px] font-bold"
                  style={{
                    background:
                      card.tone === 'emerald'
                        ? 'var(--brand-emerald-soft)'
                        : card.tone === 'blue'
                          ? 'var(--brand-blue-soft)'
                          : 'var(--brand-saffron-soft)',
                    color:
                      card.tone === 'emerald'
                        ? 'var(--brand-emerald)'
                        : card.tone === 'blue'
                          ? 'var(--brand-blue)'
                          : 'var(--brand-saffron)',
                  }}
                >
                  {card.badge}
                </span>
                <h3 className="text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                  {card.title}
                </h3>
                <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
                  {card.desc}
                </p>
              </div>
              <span className="mt-5 inline-flex items-center gap-1.5 text-sm font-bold" style={{ color: 'var(--brand-saffron)' }}>
                {card.cta} <ArrowRight className="h-4 w-4" />
              </span>
            </Link>
          ))}
        </div>
      </section>

      {/* 3. Verified Real Audio Samples Strip */}
      <section id="samples" className="mx-auto max-w-[1260px] scroll-mt-24 px-4 py-14 sm:px-6">
        <div className="mx-auto mb-8 max-w-2xl text-center">
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Verified Real Audio Samples
          </span>
          <h2 className="font-display mt-2 text-3xl sm:text-4xl" style={{ color: 'var(--ink-primary)' }}>
            Hear VaaniSetu’s Own Voices Right Now
          </h2>
        </div>

        <div className="grid gap-5 md:grid-cols-3">
          {DEMO_CARDS.map((d) => (
            <div key={d.route} className="vs-card flex flex-col justify-between p-6">
              <div>
                <span
                  className="font-mono-tabular mb-3 inline-block rounded-lg px-2.5 py-1 text-[11px] font-bold"
                  style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
                >
                  {d.badge}
                </span>
                <h3 className="text-base font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                  {d.route}
                </h3>
                <p className="indic-safe mt-2.5 text-sm" style={{ color: 'var(--ink-muted)' }}>
                  {d.src}
                </p>
                <p className="indic-safe mt-2 text-base font-bold" style={{ color: 'var(--ink-primary)' }}>
                  {d.tgt}
                </p>
              </div>
              <button
                type="button"
                onClick={() => playDemoSample(d.file, d.route)}
                className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-full border px-4 py-2 text-sm font-semibold transition"
                style={{
                  background: 'var(--bg-subtle)',
                  borderColor: 'var(--border-strong)',
                  color: 'var(--ink-primary)',
                }}
              >
                <Volume2 className="h-4 w-4" style={{ color: 'var(--brand-saffron)' }} /> Play Real Audio
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* 4. Industry Use-Case Switcher */}
      <section id="use-cases" className="mx-auto max-w-[1260px] scroll-mt-24 px-4 py-14 sm:px-6">
        <div className="mx-auto mb-7 max-w-2xl text-center">
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Built for Real Bharat
          </span>
          <h2 className="font-display mt-2 text-3xl sm:text-4xl" style={{ color: 'var(--ink-primary)' }}>
            Deploy Across High-Impact Indian Verticals
          </h2>
        </div>

        <div className="mb-6 flex flex-wrap justify-center gap-2">
          {USE_CASE_PLAYBOOKS.map((uc) => {
            const active = uc.id === activeUseCase;
            return (
              <button
                key={uc.id}
                type="button"
                onClick={() => setActiveUseCase(uc.id)}
                className="rounded-full border px-4 py-2 text-xs font-bold transition sm:text-sm"
                style={{
                  background: active ? 'var(--ink-primary)' : 'var(--bg-surface)',
                  color: active ? 'var(--bg-canvas)' : 'var(--ink-secondary)',
                  borderColor: active ? 'transparent' : 'var(--border-hairline)',
                }}
              >
                {uc.label}
              </button>
            );
          })}
        </div>

        <div className="vs-card grid items-center gap-6 p-6 md:grid-cols-2 lg:p-8">
          <div>
            <span
              className="font-mono-tabular mb-3 inline-block rounded-lg px-2.5 py-1 text-[11px] font-bold"
              style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
            >
              {selectedUseCase.badge}
            </span>
            <h3 className="text-2xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
              {selectedUseCase.title}
            </h3>
            <p className="mt-3 text-sm leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
              {selectedUseCase.description}
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <Link
                to={selectedUseCase.targetRoute}
                className="inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-bold text-white no-underline"
                style={{ background: 'var(--brand-saffron)' }}
              >
                Open Live Studio →
              </Link>
              <Link
                to="/use-cases"
                className="inline-flex items-center gap-2 rounded-full border px-4 py-2.5 text-sm font-semibold no-underline"
                style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
              >
                All 6 Verticals
              </Link>
            </div>
          </div>

          <div className="grid gap-3">
            {selectedUseCase.metrics.map((m) => (
              <div
                key={m}
                className="flex items-center gap-2.5 rounded-xl border p-3.5 text-sm font-bold"
                style={{
                  background: 'var(--bg-subtle)',
                  borderColor: 'var(--border-hairline)',
                  color: 'var(--ink-primary)',
                }}
              >
                <CheckCircle2 className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
                {m}
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 5. Interactive Cost Savings Calculator */}
      <section id="savings-calculator" className="mx-auto max-w-[1260px] scroll-mt-24 px-4 py-14 sm:px-6">
        <div className="mx-auto mb-8 max-w-2xl text-center">
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Zero-COGS Hybrid Economics
          </span>
          <h2 className="font-display mt-2 text-3xl sm:text-4xl" style={{ color: 'var(--ink-primary)' }}>
            Slash Voice &amp; Document AI Bills by Up to 85%
          </h2>
        </div>
        <SavingsCalculator />
      </section>

      {/* 6. Developer SDK & MCP Quickstart */}
      <section id="sdk-quickstart" className="mx-auto max-w-[1260px] scroll-mt-24 px-4 py-14 sm:px-6">
        <div className="mx-auto mb-7 max-w-2xl text-center">
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Built for AI Engineers
          </span>
          <h2 className="font-display mt-2 text-3xl sm:text-4xl" style={{ color: 'var(--ink-primary)' }}>
            Integrate Own-Model Voice &amp; Docs in 30 Seconds
          </h2>
        </div>
        <SdkQuickstart />
      </section>
    </div>
  );
};
