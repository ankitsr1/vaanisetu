import React, { useEffect, useRef, useState } from 'react';
import { Mic, ShieldCheck, Sliders, Square, Volume2, Zap } from 'lucide-react';
import { formatLanguageDisplayName, getLanguageMeta } from '../../data/languages';
import { DEMO_TURNS_FOR_ENGLISH, DEMO_TURNS_FOR_INDIC } from '../../data/smartFrameTranslatePresets';
import { usePlatform } from '../../context/usePlatform';
import { playSmartFrameTts, resolveInitialQTranslateTurn } from './smartFrameHudHelpers';
import { SmartGlasses3DFrame } from './SmartGlasses3DFrame';

interface QTranslatePillarPanelProps {
  targetLang: string;
  showDevControls: boolean;
}

export const QTranslatePillarPanel: React.FC<QTranslatePillarPanelProps> = ({
  targetLang,
  showDevControls,
}) => {
  const { api, audio, backendStatus, backendWs, toast, use3D } = usePlatform();
  const [noiseShield, setNoiseShield] = useState(true);
  const [alignmentMode, setAlignmentMode] = useState<'neutral' | 'polite' | 'casual'>('neutral');
  const [listening, setListening] = useState(false);
  const [busy, setBusy] = useState(false);
  const [speakingVoice, setSpeakingVoice] = useState(false);
  const [lastWav, setLastWav] = useState<{ text: string; b64: string } | null>(null);
  const [turn, setTurn] = useState<{ srcTag: string; src: string; tx: string; metrics: string } | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  const langMeta = getLanguageMeta(targetLang);
  const langName = formatLanguageDisplayName(langMeta);

  useEffect(() => {
    return () => {
      audio.stopMicCapture();
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [audio]);

  const activeTurn = turn ?? resolveInitialQTranslateTurn(targetLang, langName);

  const runDemoTurn = async (srcText: string, srcLang: string, enFallback: string, srcLabel: string) => {
    audio.ensureContext();
    setBusy(true);
    if (backendStatus === 'live') {
      try {
        const txRes = await api.translateStudioText({
          text: srcText,
          src_lang: srcLang,
          target_lang: targetLang,
          mode: 'translate',
          domain: 'general',
          tone: alignmentMode,
        });
        const output = txRes.output_text || enFallback;
        const ttsRes = await api.synthesizeStudioPreview({
          text: output,
          target_lang: targetLang,
          voice_persona: 'charvi',
          pace: 1.0,
          pitch: 0.0,
        });
        setLastWav(ttsRes.audio_wav_b64 ? { text: output, b64: ttsRes.audio_wav_b64 } : null);
        if (ttsRes.audio_wav_b64) audio.playBase64Wav(ttsRes.audio_wav_b64);
        setTurn({
          srcTag: srcLabel,
          src: srcText,
          tx: output,
          metrics: `MT ${Math.round(txRes.mt_ms)} ms · TTS ${Math.round(ttsRes.tts_ms)} ms · 0 B Disk`,
        });
        setBusy(false);
        return;
      } catch (err) {
        toast(err instanceof Error ? err.message : 'Switched to instant preview');
      }
    }
    setTurn({ srcTag: srcLabel, src: srcText, tx: enFallback, metrics: `Interactive Preview · ${langName} · 0 B Disk` });
    setBusy(false);
  };

  const playActiveOutputVoice = async () => {
    if (lastWav && lastWav.text === activeTurn.tx && lastWav.b64) {
      audio.ensureContext();
      audio.playBase64Wav(lastWav.b64);
      return;
    }
    setSpeakingVoice(true);
    const wav = await playSmartFrameTts({ text: activeTurn.tx, targetLang, langName, backendStatus, api, audio, toast });
    if (wav) setLastWav({ text: activeTurn.tx, b64: wav });
    setSpeakingVoice(false);
  };

  const toggleLiveMic = async () => {
    if (listening) {
      audio.stopMicCapture();
      setListening(false);
      if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(JSON.stringify({ type: 'flush' }));
      return;
    }
    audio.ensureContext();
    if (backendStatus === 'live' && backendWs) {
      try {
        const ws = new WebSocket(
          `${backendWs}/v1/s2s/stream?target_lang=${encodeURIComponent(targetLang)}&asr_mode=translate&tone=${encodeURIComponent(alignmentMode)}`,
        );
        ws.binaryType = 'arraybuffer';
        wsRef.current = ws;
        ws.onmessage = (ev) => {
          if (typeof ev.data === 'string') {
            const msg = JSON.parse(ev.data) as Record<string, unknown>;
            if (msg.type === 'asr') {
              setTurn((p) => ({
                srcTag: `${String(msg.lang || 'auto').toUpperCase()} · Auto-LID`,
                src: String(msg.text || ''),
                tx: p?.tx || 'Translating...',
                metrics: `ASR ${String(msg.asr_ms || 0)} ms`,
              }));
            } else if (msg.type === 'mt') {
              setTurn((p) => ({
                srcTag: p?.srcTag || 'Auto-LID',
                src: p?.src || '',
                tx: String(msg.text || ''),
                metrics: `MT ${String(msg.mt_ms || 0)} ms · 0 B Disk`,
              }));
            }
          } else if (ev.data instanceof ArrayBuffer) {
            audio.enqueuePcm16Chunk(ev.data, 24000);
          }
        };
        ws.onclose = () => {
          audio.stopMicCapture();
          setListening(false);
        };
        await audio.startMicCapture((pcm) => {
          if (ws.readyState === WebSocket.OPEN) ws.send(pcm);
        });
        setListening(true);
        toast('Speak naturally in any Indian language or English');
        return;
      } catch {
        audio.stopMicCapture();
      }
    }
    const sample = DEMO_TURNS_FOR_ENGLISH[0];
    void runDemoTurn(
      targetLang === 'en' ? sample.text : DEMO_TURNS_FOR_INDIC[0].text,
      targetLang === 'en' ? 'hi' : 'en',
      targetLang === 'en' ? sample.enFallback : (DEMO_TURNS_FOR_INDIC[0].previewByLang[targetLang] ?? DEMO_TURNS_FOR_INDIC[0].text),
      targetLang === 'en' ? 'Hindi · Auto-LID' : 'English · Auto-LID',
    );
  };

  return (
    <div data-testid="qtranslate-pillar-panel" className="vs-card p-6">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            Q-Translate AI™ — Live Hands-Free Speech Translation
          </h3>
          <p className="mt-1 text-xs" style={{ color: 'var(--ink-muted)' }}>
            Target language: {langName} · Tap Speak or choose a sample sentence below.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setNoiseShield((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold"
            style={{
              backgroundColor: noiseShield ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)',
              borderColor: noiseShield ? 'var(--brand-emerald)' : 'var(--border-hairline)',
              color: noiseShield ? 'var(--brand-emerald)' : 'var(--ink-secondary)',
            }}
          >
            <ShieldCheck className="h-3.5 w-3.5" /> Noise Shield: {noiseShield ? 'ON' : 'OFF'}
          </button>
          <label className="inline-flex items-center gap-1.5 text-xs font-bold" style={{ color: 'var(--ink-secondary)' }}>
            <Sliders className="h-3.5 w-3.5" />
            <select
              aria-label="Semantic alignment tone"
              value={alignmentMode}
              onChange={(e) => setAlignmentMode(e.target.value as 'neutral' | 'polite' | 'casual')}
              className="vs-select !w-auto !py-1.5 text-xs"
            >
              <option value="neutral">Alignment: Natural</option>
              <option value="polite">Alignment: Formal</option>
              <option value="casual">Alignment: Casual</option>
            </select>
          </label>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-[0.78fr_1.22fr]">
        <div className="rounded-2xl border p-5" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
          <div className="mb-3 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-saffron)' }}>
            Step 2 · Speak or Tap Instant Demo
          </div>
          <button
            type="button"
            data-testid="qtranslate-mic-btn"
            onClick={() => void toggleLiveMic()}
            disabled={busy}
            className="inline-flex w-full items-center justify-center gap-2 rounded-2xl px-5 py-4 text-sm font-extrabold text-white shadow-md"
            style={{ backgroundColor: listening ? '#EF4444' : 'var(--brand-saffron)' }}
          >
            {listening ? <Square className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            {listening ? 'Stop Speaking & Translate' : `Start Speaking → ${langName}`}
          </button>

          <div className="mt-4 space-y-2">
            <div className="text-[11px] font-bold uppercase" style={{ color: 'var(--ink-muted)' }}>
              One-Tap Multilingual Examples
            </div>
            {(targetLang === 'en' ? DEMO_TURNS_FOR_ENGLISH : DEMO_TURNS_FOR_INDIC).map((d) => (
              <button
                key={d.label}
                type="button"
                onClick={() =>
                  void runDemoTurn(
                    d.text,
                    'srcLang' in d ? d.srcLang : 'en',
                    'enFallback' in d ? d.enFallback : (d.previewByLang[targetLang] ?? d.text),
                    'srcLang' in d ? `${d.label.split(' · ')[0]} · Auto-LID` : 'English · Auto-LID',
                  )
                }
                className="flex w-full items-center justify-between rounded-xl border px-3 py-2 text-left text-xs font-semibold transition-[border-color] hover:border-[#F26419]"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-hairline)', color: 'var(--ink-primary)' }}
              >
                <span className="inline-flex items-center gap-1.5">
                  <Zap className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-saffron)' }} />
                  {d.label}
                </span>
                <span className="text-[11px]" style={{ color: 'var(--ink-muted)' }}>Try →</span>
              </button>
            ))}
          </div>
        </div>

        <SmartGlasses3DFrame
          pillar="q-translate"
          targetLangLabel={langName}
          enable3D={use3D}
          isActiveStream={listening || busy}
          statusBadge={showDevControls ? activeTurn.metrics : '0 B Disk · Own Models'}
          rightLensSlot={
            <div className="flex h-full flex-col justify-between gap-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-[11px] font-extrabold uppercase tracking-wider text-emerald-300">
                  Right Lens · {langName}
                </span>
                <button
                  type="button"
                  data-testid="qtranslate-play-voice-btn"
                  disabled={speakingVoice}
                  onClick={() => void playActiveOutputVoice()}
                  className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-emerald-500/20 px-3 py-1 text-[11px] font-bold text-emerald-200 transition hover:bg-emerald-500/30"
                >
                  <Volume2 className="h-3.5 w-3.5 shrink-0" /> {speakingVoice ? 'Speaking...' : 'Play 24 kHz Voice'}
                </button>
              </div>
              <p className="indic-safe text-base font-extrabold leading-relaxed text-white sm:text-lg">{activeTurn.tx}</p>
              <div className="font-mono text-[10px] text-amber-200/80">Step 3B · Live Translated Holographic Subtitle</div>
            </div>
          }
        >
          <div className="flex h-full flex-col justify-between gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[11px] font-extrabold uppercase tracking-wider text-sky-300">
                Left Lens · Heard ({activeTurn.srcTag})
              </span>
              <span className="flex items-end gap-0.5" aria-hidden="true">
                {[10, 16, 12, 18, 9].map((h, i) => (
                  <span key={i} className={`w-1 rounded-full bg-sky-400/80 ${listening || busy ? 'animate-pulse' : ''}`} style={{ height: `${h}px` }} />
                ))}
              </span>
            </div>
            <p className="indic-safe text-sm font-semibold leading-relaxed text-slate-100">{activeTurn.src}</p>
            <div className="font-mono text-[10px] text-slate-400">Step 3A · Vaani-VAD™ + Auto-LID Waveguide</div>
          </div>
        </SmartGlasses3DFrame>
      </div>
    </div>
  );
};
