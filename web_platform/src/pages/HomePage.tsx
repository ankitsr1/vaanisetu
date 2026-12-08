import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { LANGUAGES_23, getLanguageMeta } from '../data/languages';
import { usePlatform } from '../context/usePlatform';
import { SavingsCalculator } from '../components/SavingsCalculator';
import { SdkQuickstart } from '../components/SdkQuickstart';
import { SovereignHeroExperience } from '../components/home/SovereignHeroExperience';
import { HomeQuickLauncher } from '../components/home/HomeQuickLauncher';
import { InteractiveShowcaseBento } from '../components/home/InteractiveShowcaseBento';
import { VerticalStoriesShowcase } from '../components/home/VerticalStoriesShowcase';
import { HomeLowerShowcases } from '../components/home/HomeLowerShowcases';

export const HomePage: React.FC = () => {
  const navigate = useNavigate();
  const {
    targetLang,
    setTargetLang,
    use3D,
    backendWs,
    backendStatus,
    rttMs,
    waveState,
    setWaveState,
    audio,
    toast,
  } = usePlatform();

  const [listening, setListening] = useState(false);
  const [liveTurn, setLiveTurn] = useState<{ src: string; tgt: string; meta: string } | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const demoAudioRef = useRef<HTMLAudioElement | null>(null);
  const timersRef = useRef<number[]>([]);

  useEffect(() => {
    return () => {
      for (const t of timersRef.current) {
        window.clearTimeout(t);
      }
      timersRef.current = [];
      demoAudioRef.current?.pause();
      demoAudioRef.current = null;
      if (wsRef.current) {
        try {
          wsRef.current.close();
        } catch {
          // Ignore close failures during unmount
        }
        wsRef.current = null;
      }
      audio.stopMicCapture();
    };
  }, [audio]);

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

    audio.ensureContext();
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
                  meta: `Translated via Vaani-Bridge™ MT (${String(msg.mt_ms || 0)} ms)`,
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
              } else if (msg.type === 'error' || msg.type === 'session_limit') {
                toast(String(msg.detail || msg.message || 'Live session notice'));
                audio.stopMicCapture();
                setListening(false);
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

        ws.onerror = () => {
          audio.stopMicCapture();
          setListening(false);
          setWaveState('idle');
          toast('Live microphone stream disconnected cleanly');
        };
        ws.onclose = () => {
          audio.stopMicCapture();
          setListening(false);
        };

        await audio.startMicCapture((pcmBytes) => {
          if (ws.readyState === WebSocket.OPEN) ws.send(pcmBytes);
        });
        setListening(true);
        setWaveState('listening');
        toast('Listening live via VaaniSetu Sovereign GPU · Speak in any Indian language');
        return;
      } catch (err) {
        audio.stopMicCapture();
        setListening(false);
        setWaveState('idle');
        toast(err instanceof Error ? `Mic unavailable: ${err.message}` : 'Unable to start live microphone');
        return;
      }
    }

    const tgtMeta = getLanguageMeta(targetLang);
    setListening(true);
    setWaveState('listening');
    const t1 = window.setTimeout(() => {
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
      const t2 = window.setTimeout(() => setWaveState('idle'), 1200);
      timersRef.current.push(t2);
    }, 650);
    timersRef.current.push(t1);
  };

  const playDemoSample = (url: string, label: string) => {
    demoAudioRef.current?.pause();
    const el = new Audio(url);
    demoAudioRef.current = el;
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

  const heroLangAllowed = LANGUAGES_23.some((l) => l.code === targetLang && l.tier === 'production');

  return (
    <div>
      <SovereignHeroExperience
        visualState={waveState}
        audioLevel={listening ? 0.72 : 0.14}
        enable3D={use3D}
        isListening={listening}
        targetLang={heroLangAllowed ? targetLang : 'hi'}
        liveRttMs={backendStatus === 'live' ? rttMs : null}
        liveConnected={backendStatus === 'live'}
        onToggleMic={() => void toggleHeroLiveMic()}
        onChangeTargetLang={(lang) => setTargetLang(lang)}
        onNavigate={(path) => navigate(path)}
      />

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

      <HomeQuickLauncher />
      <InteractiveShowcaseBento onNavigate={(path) => navigate(path)} />
      <VerticalStoriesShowcase onNavigate={(path) => navigate(path)} />
      <HomeLowerShowcases onPlayDemoSample={playDemoSample} />

      <section id="savings-calculator" className="mx-auto max-w-[1260px] scroll-mt-24 px-4 py-12 sm:px-6">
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

      <section id="sdk-quickstart" className="mx-auto max-w-[1260px] scroll-mt-24 px-4 py-12 sm:px-6">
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
