import React, { useEffect, useRef, useState } from 'react';
import { Download, Mic, Play, RefreshCw, Square, Volume2 } from 'lucide-react';
import { LANGUAGES_23, formatDropdownLanguageLabel, formatLanguageDisplayName, getLanguageMeta } from '../data/languages';
import { usePlatform } from '../context/usePlatform';

const DEFAULT_SCRIPT_BY_LANG: Record<string, string> = {
  hi: 'नमस्ते, आपका ओपीडी टोकन नंबर 14 काउंटर 2 पर तैयार है।',
  ta: 'வணக்கம், உங்கள் OPD டோக்கன் எண் 14 கவுண்டர் 2-இல் தயாராக உள்ளது.',
  te: 'నమస్కారం, మీ OPD టోకెన్ నంబర్ 14 కౌంటర్ 2 వద్ద సిద్ధంగా ఉంది.',
  bn: 'নমস্কার, আপনার ওপিডি টোকেন নম্বর ১৪ কাউন্টার ২-এ প্রস্তুত।',
  mr: 'नमस्कार, तुमचा ओपीडी टोकन क्रमांक १४ काउंटर २ वर तयार आहे.',
  kn: 'ನಮಸ್ಕಾರ, ನಿಮ್ಮ OPD ಟೋಕನ್ ಸಂಖ್ಯೆ 14 ಕೌಂಟರ್ 2 ರಲ್ಲಿ ಸಿದ್ಧವಾಗಿದೆ.',
  ml: 'നമസ്കാരം, നിങ്ങളുടെ OPD ടോക്കൺ നമ്പർ 14 കൗണ്ടർ 2-ൽ തയ്യാറാണ്.',
  gu: 'નમસ્તે, તમારો OPD ટોકન નંબર 14 કાઉન્ટਰ 2 પર તૈયાર છે.',
  pa: 'ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ, ਤੁਹਾਡਾ OPD ਟੋਕਨ ਨੰਬਰ 14 ਕਾਊਂਟਰ 2 ਤੇ ਤਿਆਰ ਹੈ।',
  or: 'ନମସ୍କାର, ଆପଣଙ୍କ OPD ଟୋକେନ୍ ନମ୍ବର ୧୪ କାଉଣ୍ଟର ୨ରେ ପ୍ରସ୍ତୁତ ଅଛି।',
  en: 'Hello, VaaniSetu sovereign speech and document workflows are ready at Counter 2.',
};

const SCENARIO_PRESETS = [
  { label: 'OPD · हिन्दी', lang: 'hi', text: DEFAULT_SCRIPT_BY_LANG.hi },
  { label: 'Logistics · தமிழ்', lang: 'ta', text: DEFAULT_SCRIPT_BY_LANG.ta },
  { label: 'Railway · తెలుగు', lang: 'te', text: DEFAULT_SCRIPT_BY_LANG.te },
  { label: 'Banking · বাংলা', lang: 'bn', text: DEFAULT_SCRIPT_BY_LANG.bn },
  { label: 'Support · EN', lang: 'en', text: DEFAULT_SCRIPT_BY_LANG.en },
];

const buildPreviewWavBase64 = (durationSec = 0.45): string => {
  const sampleRate = 24000;
  const numSamples = Math.floor(sampleRate * durationSec);
  const buffer = new ArrayBuffer(44 + numSamples * 2);
  const view = new DataView(buffer);
  const writeStr = (off: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i));
  };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + numSamples * 2, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, numSamples * 2, true);
  for (let i = 0; i < numSamples; i++) {
    const t = i / sampleRate;
    const env = Math.sin((i / numSamples) * Math.PI);
    const val = Math.sin(2 * Math.PI * 330 * t) * 0.25 * env;
    view.setInt16(44 + i * 2, Math.round(val * 32767), true);
  }
  const bytes = new Uint8Array(buffer);
  let bin = '';
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return typeof btoa !== 'undefined' ? btoa(bin) : '';
};

const INITIAL_DUB_LINES = [
  { id: 'line_1', speaker: 'Doctor (Charvi)', src: 'Take one tablet after meals twice a day.', tgt: 'दिन में दो बार भोजन के बाद एक गोली लें।' },
  { id: 'line_2', speaker: 'Coordinator (Arjun)', src: 'Collect your report at Counter 4.', tgt: 'अपनी रिपोर्ट काउंटर 4 से प्राप्त करें।' },
];

const DEFAULT_STUDIO_PERSONAS: Array<{ id: string; label: string }> = [
  { id: 'charvi', label: 'Charvi · Conversational' },
  { id: 'arjun', label: 'Arjun · Clinical OPD' },
  { id: 'meera', label: 'Meera · Concierge' },
  { id: 'satvik', label: 'Satvik · Broadcast' },
  { id: 'dev', label: 'Dev · Logistics' },
];

export const ContentStudioPage: React.FC = () => {
  const {
    targetLang,
    setTargetLang,
    persona,
    setPersona,
    tone,
    setTone,
    pace,
    setPace,
    pitch,
    setPitch,
    backendStatus,
    api,
    audio,
    toast,
  } = usePlatform();

  const [scriptText, setScriptText] = useState(
    DEFAULT_SCRIPT_BY_LANG[targetLang] ?? DEFAULT_SCRIPT_BY_LANG.hi,
  );
  const [userEditedScript, setUserEditedScript] = useState(false);
  const effectiveScript = userEditedScript
    ? scriptText
    : (DEFAULT_SCRIPT_BY_LANG[targetLang] ?? DEFAULT_SCRIPT_BY_LANG.hi);
  const [waveTick, setWaveTick] = useState(14);
  const [deckPlaying, setDeckPlaying] = useState(false);
  const [deckTtfaMs, setDeckTtfaMs] = useState('342 ms');
  const [lastWavB64, setLastWavB64] = useState(() => buildPreviewWavBase64());
  const [dubLines, setDubLines] = useState(INITIAL_DUB_LINES);
  const [transformInput, setTransformInput] = useState(
    'Confirmed my railway ticket from Kanpur to Chennai.',
  );
  const [translateOut, setTranslateOut] = useState('');
  const [cloneName, setCloneName] = useState('Regional Anchor Voice');
  const [dpdpConsent, setDpdpConsent] = useState(true);
  const [studioPersonas, setStudioPersonas] = useState(DEFAULT_STUDIO_PERSONAS);
  const scrubTimerRef = useRef<number | null>(null);
  const waveTickRef = useRef(14);

  const tgtMeta = getLanguageMeta(targetLang);

  useEffect(() => {
    if (backendStatus !== 'live') return;
    let cancelled = false;
    void api
      .getStudioVoices()
      .then((res) => {
        if (cancelled) return;
        if (Array.isArray(res.personas) && res.personas.length > 0) {
          const normalized = res.personas
            .map((p: { id?: string; label?: string; name?: string; style?: string }) => {
              const id = String(p.id || '').trim();
              const label =
                String(p.label || '').trim() ||
                (p.name ? `${String(p.name).trim()}${p.style ? ` · ${String(p.style).trim()}` : ''}` : id);
              return { id, label };
            })
            .filter((p) => p.id.length > 0 && p.label.length > 0);
          if (normalized.length > 0) {
            setStudioPersonas(normalized);
          }
        }
      })
      .catch(() => {
        // Keep built-in sovereign persona roster cleanly
      });
    return () => {
      cancelled = true;
    };
  }, [api, backendStatus]);

  useEffect(() => {
    return () => {
      if (scrubTimerRef.current) window.clearInterval(scrubTimerRef.current);
    };
  }, []);

  const stopDeckPlayback = () => {
    if (scrubTimerRef.current) {
      window.clearInterval(scrubTimerRef.current);
      scrubTimerRef.current = null;
    }
    audio.stopPlayback();
    setDeckPlaying(false);
  };

  const toggleDeckPlay = () => {
    if (deckPlaying) {
      stopDeckPlayback();
      return;
    }
    setDeckPlaying(true);
    waveTickRef.current = 2;
    setWaveTick(2);
    if (lastWavB64) {
      audio.playBase64Wav(lastWavB64, () => stopDeckPlayback());
    }
    if (scrubTimerRef.current) window.clearInterval(scrubTimerRef.current);
    scrubTimerRef.current = window.setInterval(() => {
      const nextTick = waveTickRef.current + 2;
      if (nextTick >= 34) {
        waveTickRef.current = 14;
        setWaveTick(14);
        stopDeckPlayback();
        return;
      }
      waveTickRef.current = nextTick;
      setWaveTick(nextTick);
    }, 110);
  };

  const synthesizePreview = async () => {
    audio.ensureContext();
    setWaveTick(8);
    if (backendStatus === 'live') {
      try {
        const res = await api.synthesizeStudioPreview({
          text: effectiveScript,
          target_lang: targetLang,
          voice_persona: persona,
          pace,
          pitch,
        });
        setLastWavB64(res.audio_wav_b64);
        setDeckTtfaMs(`${res.tts_ms} ms`);
        setDeckPlaying(true);
        audio.playBase64Wav(res.audio_wav_b64, () => stopDeckPlayback());
        toast(`Synthesized ${res.sample_rate_hz} Hz preview in ${res.tts_ms} ms`);
        return;
      } catch (err) {
        toast(err instanceof Error ? err.message : 'Preview synthesis failed');
        return;
      }
    }
    const demoWav = buildPreviewWavBase64();
    setLastWavB64(demoWav);
    setDeckTtfaMs('342 ms');
    toggleDeckPlay();
    toast(`Preview waveform animated for ${tgtMeta.nativeName} (0 B disk audio)`);
  };

  const regenerateDubLine = async (id: string, text: string) => {
    audio.ensureContext();
    if (backendStatus === 'live') {
      try {
        const res = await api.dubStudioLine({
          block_id: id,
          text,
          src_lang: 'en',
          target_lang: targetLang,
          voice_persona: persona,
          pace,
          pitch,
          tone,
        });
        setDubLines((prev) => prev.map((l) => (l.id === id ? { ...l, tgt: res.translated_text } : l)));
        if (res.audio_wav_b64) audio.playBase64Wav(res.audio_wav_b64);
        toast(`Re-dubbed ${id} in ${res.total_ms} ms`);
        return;
      } catch (err) {
        toast(err instanceof Error ? err.message : `Failed to re-dub line ${id}`);
        return;
      }
    }
    toast(`Updated dubbing line ${id} (${tgtMeta.name})`);
  };

  const runTextTransform = async (mode: 'translate' | 'translit' | 'codemix') => {
    const sourceText = transformInput.trim() || effectiveScript;
    if (backendStatus === 'live') {
      try {
        const res = await api.translateStudioText({
          text: sourceText,
          src_lang: 'en',
          target_lang: targetLang,
          mode,
          domain: 'general',
          tone,
        });
        setTranslateOut(`${res.output_text}\nLatin: ${res.latin_transliteration}`);
        return;
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Studio transform failed';
        setTranslateOut(`Error: ${msg}`);
        toast(msg);
        return;
      }
    }
    const sampleNative = DEFAULT_SCRIPT_BY_LANG[targetLang] ?? DEFAULT_SCRIPT_BY_LANG.hi;
    if (mode === 'translit') {
      setTranslateOut(
        `Latin Transliteration (${tgtMeta.name}): "Namaste / Vanakkam — railway ticket confirmed via Kanpur & Chennai UPI counter."`,
      );
    } else if (mode === 'codemix') {
      setTranslateOut(
        `Hinglish / Code-Mix (${tgtMeta.name}): "${sourceText}" + domain terms [IRCTC, PNR, UPI, OPD Counter #4]`,
      );
    } else {
      setTranslateOut(`Translated (${tgtMeta.nativeName}): ${sampleNative}`);
    }
  };

  return (
    <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Content Studio &amp; Own-Model Voice Synthesis
          </span>
          <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            Neural Voices, Multi-Speaker Dubbing &amp; Cloning
          </h1>
        </div>
      </div>

      {/* 1-2-3 Guided Strip */}
      <div
        className="mb-5 rounded-2xl border px-4 py-2.5 text-xs font-semibold"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-hairline)', color: 'var(--ink-secondary)' }}
      >
        <strong style={{ color: 'var(--brand-saffron)' }}>Quick Flow:</strong> 1. Pick Language &amp; Voice → 2. Type or Pick Script → 3. Play or Download WAV
      </div>

      {/* Voices & TTS Workbench */}
      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <div className="vs-card p-6">
          <label htmlFor="studio-lang-select" className="mb-1.5 block text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-secondary)' }}>
            Output Voice Language (22 Scheduled + English)
          </label>
          <select
            id="studio-lang-select"
            value={targetLang}
            onChange={(e) => {
              setUserEditedScript(false);
              setTargetLang(e.target.value);
            }}
            className="vs-select mb-5"
          >
            {LANGUAGES_23.map((l) => (
              <option key={l.code} value={l.code}>
                {formatDropdownLanguageLabel(l)}
              </option>
            ))}
          </select>

          <div className="mb-1.5 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-secondary)' }}>
            Neural Voice Persona
          </div>
          <div className="mb-4 flex flex-wrap gap-2">
            {studioPersonas.map(({ id, label: lbl }) => (
              <button
                key={id}
                type="button"
                onClick={() => setPersona(id)}
                className="rounded-full border px-3 py-1.5 text-xs font-bold"
                style={{
                  background: persona === id ? 'var(--ink-primary)' : 'var(--bg-subtle)',
                  color: persona === id ? 'var(--bg-canvas)' : 'var(--ink-primary)',
                  borderColor: 'var(--border-hairline)',
                }}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div className="mb-1.5 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-secondary)' }}>
            Delivery Tone
          </div>
          <div className="mb-5 flex flex-wrap gap-2">
            {['neutral', 'polite', 'casual'].map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTone(t)}
                className="rounded-full border px-3 py-1.5 text-xs font-bold capitalize"
                style={{
                  background: tone === t ? 'var(--brand-saffron-soft)' : 'var(--bg-subtle)',
                  borderColor: tone === t ? 'var(--brand-saffron)' : 'var(--border-hairline)',
                  color: tone === t ? 'var(--brand-saffron)' : 'var(--ink-primary)',
                }}
              >
                {t}
              </button>
            ))}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="studio-pace" className="font-mono-tabular mb-1 block text-xs font-bold">
                Pace: {pace.toFixed(2)}x
              </label>
              <input
                id="studio-pace"
                type="range"
                min={0.75}
                max={1.35}
                step={0.05}
                value={pace}
                onChange={(e) => setPace(Number(e.target.value))}
                className="w-full"
                style={{ accentColor: 'var(--brand-saffron)' }}
              />
            </div>
            <div>
              <label htmlFor="studio-pitch" className="font-mono-tabular mb-1 block text-xs font-bold">
                Pitch: {pitch >= 0 ? '+' : ''}
                {Math.round(pitch * 100)}%
              </label>
              <input
                id="studio-pitch"
                type="range"
                min={-0.3}
                max={0.3}
                step={0.05}
                value={pitch}
                onChange={(e) => setPitch(Number(e.target.value))}
                className="w-full"
                style={{ accentColor: 'var(--brand-saffron)' }}
              />
            </div>
          </div>
        </div>

        <div className="vs-card p-6">
          <div className="mb-3 flex flex-wrap gap-1.5">
            {SCENARIO_PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  setUserEditedScript(true);
                  setTargetLang(p.lang);
                  setScriptText(p.text);
                }}
                className="rounded-full border px-2.5 py-1 text-xs font-bold"
                style={{
                  background: 'var(--bg-subtle)',
                  borderColor: 'var(--border-hairline)',
                  color: 'var(--ink-primary)',
                }}
              >
                {p.label}
              </button>
            ))}
          </div>

          <label
            htmlFor="studio-script-input"
            className="mb-1.5 block text-xs font-extrabold uppercase tracking-wider"
            style={{ color: 'var(--ink-secondary)' }}
          >
            Text to Speak in {formatLanguageDisplayName(tgtMeta)}
          </label>
          <textarea
            id="studio-script-input"
            value={effectiveScript}
            onChange={(e) => {
              setUserEditedScript(true);
              setScriptText(e.target.value);
            }}
            rows={4}
            className="vs-textarea indic-safe"
            style={{ direction: tgtMeta.rtl ? 'rtl' : 'ltr' }}
          />

          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void synthesizePreview()}
              className="inline-flex flex-1 items-center justify-center gap-2 rounded-full px-5 py-2.5 text-sm font-bold text-white"
              style={{ background: 'var(--brand-saffron)' }}
            >
              <Volume2 className="h-4 w-4" /> Synthesize 24 kHz Voice
            </button>
          </div>

          {/* Animated Acoustic Waveform Deck with Play/Stop, Scrub & Export .wav */}
          <div className="mt-4 rounded-2xl p-4" style={{ background: 'var(--bg-subtle)' }}>
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs font-bold">
              <span>Acoustic Waveform Deck</span>
              <div className="flex items-center gap-2">
                <span className="font-mono-tabular rounded px-2 py-0.5 text-[11px]" style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
                  TTFA {deckTtfaMs} · 24 kHz
                </span>
                <a
                  href={`data:audio/wav;base64,${lastWavB64}`}
                  download={`vaanisetu_${targetLang}.wav`}
                  data-testid="studio-export-wav"
                  className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-bold no-underline"
                  style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
                >
                  <Download className="h-3 w-3" /> Export .wav
                </a>
              </div>
            </div>
            <div className="flex h-12 items-center gap-1">
              {Array.from({ length: 32 }, (_, idx) => (
                <div
                  key={idx}
                  className="flex-1 rounded transition-all"
                  style={{
                    height: `${14 + Math.round(Math.abs(Math.sin(idx * 0.6)) * 30)}px`,
                    background: idx < waveTick ? 'var(--brand-saffron)' : 'var(--border-strong)',
                  }}
                />
              ))}
            </div>
            <div className="mt-2.5 flex items-center gap-3">
              <button
                type="button"
                onClick={toggleDeckPlay}
                data-testid="studio-deck-play-btn"
                className="inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-bold text-white"
                style={{ background: deckPlaying ? '#EF4444' : 'var(--ink-primary)', color: 'var(--bg-canvas)' }}
              >
                {deckPlaying ? <Square className="h-3 w-3" /> : <Play className="h-3 w-3" />}
                {deckPlaying ? 'Stop' : 'Play'}
              </button>
              <input
                aria-label="Waveform playback scrubber"
                type="range"
                min={0}
                max={32}
                value={waveTick}
                onChange={(e) => setWaveTick(Number(e.target.value))}
                className="flex-1"
                style={{ accentColor: 'var(--brand-saffron)' }}
              />
            </div>
          </div>
        </div>
      </div>

      {/* Dubbing Editor & DPDP Voice Cloning */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="vs-card p-6">
          <h2 className="mb-3 text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            Line-by-Line Multi-Speaker Dubbing Studio
          </h2>
          <div className="grid gap-3">
            {dubLines.map((line) => (
              <div key={line.id} className="rounded-xl border p-3" style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
                <div className="mb-1 flex items-center justify-between text-xs font-bold">
                  <span style={{ color: 'var(--brand-saffron)' }}>{line.speaker}</span>
                  <button
                    type="button"
                    onClick={() => void regenerateDubLine(line.id, line.src)}
                    className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-bold"
                    style={{ background: 'var(--bg-surface-solid)', color: 'var(--ink-primary)' }}
                  >
                    <RefreshCw className="h-3 w-3" /> Regenerate Line
                  </button>
                </div>
                <input
                  aria-label={`Source text for ${line.id}`}
                  value={line.src}
                  onChange={(e) =>
                    setDubLines((prev) => prev.map((x) => (x.id === line.id ? { ...x, src: e.target.value } : x)))
                  }
                  className="mb-1 w-full bg-transparent text-xs"
                  style={{ color: 'var(--ink-muted)' }}
                />
                <div className="indic-safe text-sm font-bold" style={{ color: 'var(--ink-primary)' }}>
                  {line.tgt}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="vs-card p-6">
          <h2 className="mb-3 text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            Text Transliterate / Code-Mix &amp; DPDP Voice Clone
          </h2>
          <label htmlFor="studio-transform-input" className="mb-1 block text-xs font-bold" style={{ color: 'var(--ink-secondary)' }}>
            Input Text for Translation / Transliteration / Code-Mix
          </label>
          <textarea
            id="studio-transform-input"
            value={transformInput}
            onChange={(e) => setTransformInput(e.target.value)}
            rows={2}
            className="vs-textarea mb-3 text-xs"
          />
          <div className="mb-3 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void runTextTransform('translate')}
              className="rounded-xl border px-3 py-1.5 text-xs font-bold"
              style={{ borderColor: 'var(--border-strong)' }}
            >
              Translate
            </button>
            <button
              type="button"
              onClick={() => void runTextTransform('translit')}
              className="rounded-xl border px-3 py-1.5 text-xs font-bold"
              style={{ borderColor: 'var(--border-strong)' }}
            >
              Transliterate (Latin)
            </button>
            <button
              type="button"
              onClick={() => void runTextTransform('codemix')}
              className="rounded-xl border px-3 py-1.5 text-xs font-bold"
              style={{ borderColor: 'var(--border-strong)' }}
            >
              Code-Mix Glossary
            </button>
          </div>
          {translateOut && (
            <div
              data-testid="studio-transform-output"
              className="mb-4 whitespace-pre-wrap rounded-xl p-3 text-xs font-semibold"
              style={{ background: 'var(--bg-subtle)', color: 'var(--ink-primary)' }}
            >
              {translateOut}
            </div>
          )}

          <div className="border-t pt-4" style={{ borderColor: 'var(--border-hairline)' }}>
            <div className="mb-2 flex items-center justify-between text-xs font-bold">
              <span>DPDP-Consented Custom Voice Profile (≤15s · 0 B Raw Audio Persisted)</span>
            </div>
            <div className="flex flex-wrap gap-2">
              <input
                aria-label="Voice clone profile name"
                value={cloneName}
                onChange={(e) => setCloneName(e.target.value)}
                className="vs-input !w-auto flex-1 text-xs"
              />
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold text-white" style={{ background: 'var(--ink-primary)', color: 'var(--bg-canvas)' }}>
                <Mic className="h-3.5 w-3.5" /> Upload Reference (≤15s)
                <input
                  type="file"
                  accept="audio/*"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.currentTarget.value = '';
                    if (!file) return;
                    if (!dpdpConsent) {
                      toast('Enable DPDP speaker consent first');
                      return;
                    }
                    if (backendStatus === 'live') {
                      void api
                        .registerVoiceCloneProfile({
                          file,
                          profileName: cloneName,
                          targetLang,
                          dpdpConsentConfirmed: dpdpConsent,
                        })
                        .then((res) => {
                          toast(
                            `Registered "${String(res.profile_name || cloneName)}" (${String(res.profile_id || 'ok')} · ${String(res.duration_sec ?? '')}s · 0 B raw audio saved)`,
                          );
                        })
                        .catch((err) => {
                          toast(err instanceof Error ? err.message : 'Voice profile registration failed');
                        });
                      return;
                    }
                    toast(`Registered DPDP metadata profile "${cloneName}" (0 B raw audio saved)`);
                  }}
                />
              </label>
            </div>
            <label className="mt-2 flex items-center gap-2 text-xs" style={{ color: 'var(--ink-muted)' }}>
              <input type="checkbox" checked={dpdpConsent} onChange={(e) => setDpdpConsent(e.target.checked)} />
              Explicit DPDP speaker consent verified (metadata-only storage)
            </label>
            {!dpdpConsent && (
              <div className="mt-1.5 text-xs font-semibold" style={{ color: '#D97706' }}>
                Check DPDP consent above before uploading a voice reference sample.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
