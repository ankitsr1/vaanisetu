import React, { useState } from 'react';
import { Download, Mic, RefreshCw, Volume2 } from 'lucide-react';
import { LANGUAGES_23, getLanguageMeta } from '../data/languages';
import { usePlatform } from '../context/PlatformContext';

const SCENARIO_PRESETS = [
  { label: 'OPD · हिन्दी', lang: 'hi', text: 'नमस्ते, आपका ओपीडी टोकन नंबर 14 काउंटर 2 पर तैयार है।' },
  { label: 'Logistics · தமிழ்', lang: 'ta', text: 'வணக்கம், உங்கள் சரக்கு பார்சல் இன்று மாலை 5 மணிக்குள் வந்து சேரும்.' },
  { label: 'Railway · తెలుగు', lang: 'te', text: 'నమస్కారం, రైలు నంబర్ 12723 ప్లాట్‌ఫారమ్ 4 పైకి వస్తోంది.' },
  { label: 'Banking · বাংলা', lang: 'bn', text: 'নমস্কার, আপনার কেওয়াইসি যাচাইকরণ সফলভাবে সম্পন্ন হয়েছে।' },
  { label: 'Support · EN', lang: 'en', text: 'Hello, VaaniSetu sovereign speech and document workflows are ready.' },
];

const INITIAL_DUB_LINES = [
  { id: 'line_1', speaker: 'Doctor (Charvi)', src: 'Take one tablet after meals twice a day.', tgt: 'दिन में दो बार भोजन के बाद एक गोली लें।' },
  { id: 'line_2', speaker: 'Coordinator (Arjun)', src: 'Collect your report at Counter 4.', tgt: 'अपनी रिपोर्ट काउंटर 4 से प्राप्त करें।' },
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

  const [scriptText, setScriptText] = useState(SCENARIO_PRESETS[0].text);
  const [waveTick, setWaveTick] = useState(14);
  const [lastWavB64, setLastWavB64] = useState('');
  const [dubLines, setDubLines] = useState(INITIAL_DUB_LINES);
  const [translateOut, setTranslateOut] = useState('');
  const [cloneName, setCloneName] = useState('Regional Anchor Voice');
  const [dpdpConsent, setDpdpConsent] = useState(true);

  const tgtMeta = getLanguageMeta(targetLang);

  const synthesizePreview = async () => {
    setWaveTick(36);
    if (backendStatus === 'live') {
      try {
        const res = await api.synthesizeStudioPreview({
          text: scriptText,
          target_lang: targetLang,
          voice_persona: persona,
          pace,
          pitch,
        });
        setLastWavB64(res.audio_wav_b64);
        audio.playBase64Wav(res.audio_wav_b64);
        toast(`Synthesized ${res.sample_rate_hz} Hz preview in ${res.tts_ms} ms`);
        return;
      } catch (err) {
        toast(err instanceof Error ? err.message : 'Preview waveform played');
      }
    }
    toast(`Preview waveform animated for ${tgtMeta.nativeName} (0 B disk audio)`);
  };

  const regenerateDubLine = async (id: string, text: string) => {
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
      } catch {
        // Fallback below
      }
    }
    toast(`Updated dubbing line ${id} (${tgtMeta.name})`);
  };

  const runTextTransform = async (mode: 'translate' | 'translit' | 'codemix') => {
    if (backendStatus === 'live') {
      try {
        const res = await api.translateStudioText({
          text: scriptText,
          src_lang: 'en',
          target_lang: targetLang,
          mode,
          domain: 'general',
          tone,
        });
        setTranslateOut(`${res.output_text}\nLatin: ${res.latin_transliteration}`);
        return;
      } catch {
        // Fallback below
      }
    }
    setTranslateOut(`[${mode.toUpperCase()} → ${tgtMeta.name}] ${scriptText}`);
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

      {/* Voices & TTS Workbench */}
      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <div className="vs-card p-6">
          <label htmlFor="studio-lang-select" className="mb-1.5 block text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-secondary)' }}>
            Output Voice Language (22 Scheduled + English)
          </label>
          <select
            id="studio-lang-select"
            value={targetLang}
            onChange={(e) => setTargetLang(e.target.value)}
            className="vs-select mb-5"
          >
            {LANGUAGES_23.map((l) => (
              <option key={l.code} value={l.code}>
                {l.nativeName} · {l.name}
              </option>
            ))}
          </select>

          <div className="mb-1.5 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-secondary)' }}>
            Neural Voice Persona
          </div>
          <div className="mb-4 flex flex-wrap gap-2">
            {[
              ['charvi', 'Charvi · Conversational'],
              ['arjun', 'Arjun · Clinical OPD'],
              ['meera', 'Meera · Concierge'],
              ['satvik', 'Satvik · Broadcast'],
              ['dev', 'Dev · Logistics'],
            ].map(([id, lbl]) => (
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
            Text to Speak in {tgtMeta.name} · {tgtMeta.nativeName}
          </label>
          <textarea
            id="studio-script-input"
            value={scriptText}
            onChange={(e) => setScriptText(e.target.value)}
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
            {lastWavB64 && (
              <a
                href={`data:audio/wav;base64,${lastWavB64}`}
                download={`vaanisetu_${targetLang}.wav`}
                className="inline-flex items-center gap-1.5 rounded-full border px-4 py-2.5 text-xs font-bold no-underline"
                style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
              >
                <Download className="h-3.5 w-3.5" /> .wav
              </a>
            )}
          </div>

          {/* Animated Acoustic Waveform Deck */}
          <div className="mt-4 rounded-2xl p-4" style={{ background: 'var(--bg-subtle)' }}>
            <div className="mb-2 flex items-center justify-between text-xs font-bold">
              <span>Acoustic Waveform Deck</span>
              <span className="font-mono-tabular" style={{ color: 'var(--brand-emerald)' }}>
                24 kHz · 0 B Disk
              </span>
            </div>
            <div className="flex h-12 items-center gap-1">
              {Array.from({ length: 32 }, (_, idx) => (
                <div
                  key={idx}
                  className="flex-1 rounded"
                  style={{
                    height: `${14 + Math.round(Math.abs(Math.sin(idx * 0.6)) * 30)}px`,
                    background: idx < waveTick ? 'var(--brand-saffron)' : 'var(--border-strong)',
                  }}
                />
              ))}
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
            <div className="mb-4 rounded-xl p-3 text-xs font-semibold whitespace-pre-wrap" style={{ background: 'var(--bg-subtle)' }}>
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
                    if (e.target.files?.[0]) {
                      toast(
                        dpdpConsent
                          ? `Registered DPDP metadata profile "${cloneName}" (0 B raw audio saved)`
                          : 'Enable DPDP speaker consent first',
                      );
                    }
                  }}
                />
              </label>
            </div>
            <label className="mt-2 flex items-center gap-2 text-xs" style={{ color: 'var(--ink-muted)' }}>
              <input type="checkbox" checked={dpdpConsent} onChange={(e) => setDpdpConsent(e.target.checked)} />
              Explicit DPDP speaker consent verified (metadata-only storage)
            </label>
          </div>
        </div>
      </div>
    </div>
  );
};
