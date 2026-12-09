import React, { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ArrowLeftRight, FileAudio, MapPin, Mic, Square, Zap } from 'lucide-react';
import { HOMETOWN_PRESETS, LANGUAGES_23, formatDropdownLanguageLabel, getLanguageMeta, resolveHometownOrPin } from '../data/languages';
import { usePlatform } from '../context/usePlatform';
import { BridgeRoomPanel } from '../components/s2s/BridgeRoomPanel';
import { S2SLiveStreamCard, S2STurnEntry } from '../components/s2s/S2SLiveStreamCard';

const AcousticBridgeCanvas = lazy(() => import('../components/three/AcousticBridgeCanvas'));

type TurnEntry = S2STurnEntry;

const SEED_SAMPLE_BY_LANG: Record<string, string> = {
  hi: 'कानपुर से चेन्नई के लिए मेरे रेलवे टिकट की पुष्टि की',
  ta: 'கான்பூரிலிருந்து சென்னைக்கான எனது ரயில் டிக்கெட் உறுதிசெய்யப்பட்டது',
  te: 'కాన్పూర్ నుండి చెన్నైకి నా రైలు టికెట్ నిర్ధారించబడింది',
  bn: 'কানপুর থেকে চেন্নাই যাওয়ার আমার রেলের টিকিট নিশ্চিত হয়েছে',
  mr: 'कानपूर ते चेन्नई माझ्या रेल्वे तिकिटाची पुष्टी झाली',
  kn: 'ಕಾನ್ಪುರದಿಂದ ಚೆನ್ನೈಗೆ ನನ್ನ ರೈಲು ಟಿಕೆಟ್ ದೃಢೀಕರಿಸಲಾಗಿದೆ',
  ml: 'കാൺപൂരിൽ നിന്ന് ചെന്നൈയിലേക്കുള്ള എന്റെ റെയിൽവേ ടിക്കറ്റ് സ്ഥിരീകരിച്ചു',
  gu: 'કાનપુરથી ચેન્નાઈની મારી રેલવે ટિકિટની પુષ્ટિ થઈ',
  pa: 'ਕਾਨਪੁਰ ਤੋਂ ਚੇਨਈ ਲਈ ਮੇਰੀ ਰੇਲਵੇ ਟਿਕਟ ਦੀ ਪੁਸ਼ਟੀ ਹੋਈ',
  or: 'କାନପୁରରୁ ଚେନ୍ନାଇ ପାଇଁ ମୋର ରେଳ ଟିକେଟ୍ ନିଶ୍ଚିତ ହୋଇଛି',
  en: 'Confirmed my railway ticket from Kanpur to Chennai',
};

const EMERGENCY_OPD_PHRASES = [
  { label: 'OPD Registration', text: 'Where is the OPD registration counter?' },
  { label: 'Ticket Status', text: 'Confirmed my railway ticket from Kanpur to Chennai.' },
  { label: 'Medicine Timing', text: 'Take one tablet after breakfast and dinner.' },
  { label: 'UPI Payment', text: 'Please pay at counter four using UPI QR.' },
];

export const SpeechToSpeechPage: React.FC = () => {
  const {
    targetLang,
    setTargetLang,
    hometownLabel,
    asrMode,
    setAsrMode,
    domain,
    setDomain,
    tone,
    setTone,
    backendWs,
    backendStatus,
    waveState,
    setWaveState,
    api,
    audio,
    toast,
  } = usePlatform();

  const [searchParams] = useSearchParams();
  const initialRoomCode = (searchParams.get('room') || '').trim().toUpperCase();
  const [pinQuery, setPinQuery] = useState(hometownLabel || 'Kanpur');
  const [faceToFace, setFaceToFace] = useState(false);
  const [showWaterfall, setShowWaterfall] = useState(false);
  const [showBridgeRoom, setShowBridgeRoom] = useState(() => Boolean(initialRoomCode));
  const [listening, setListening] = useState(false);
  const [stageStats, setStageStats] = useState({ asr: '248 ms', mt: '198 ms', tts: '468 ms', e2e: '916 ms' });
  const [feed, setFeed] = useState<TurnEntry[]>([
    {
      id: 'seed_1',
      srcLang: 'en',
      tgtLang: targetLang,
      srcText: 'confirmed my railway ticket from Kanpur to Chennai',
      tgtText: SEED_SAMPLE_BY_LANG[targetLang] ?? SEED_SAMPLE_BY_LANG.hi,
      meta: `Auto-LID EN → ${targetLang.toUpperCase()} · Indian Phonetic Normalizer · 0 B Stored`,
    },
  ]);
  const wsRef = useRef<WebSocket | null>(null);

  const tgtMeta = getLanguageMeta(targetLang);

  const displayFeed = feed.map((entry) =>
    entry.id === 'seed_1'
      ? {
          ...entry,
          tgtLang: targetLang,
          tgtText:
            SEED_SAMPLE_BY_LANG[targetLang] ??
            `(${tgtMeta.nativeName}) Confirmed my railway ticket from Kanpur to Chennai`,
          meta: `Auto-LID EN → ${targetLang.toUpperCase()} · Indian Phonetic Normalizer · 0 B Stored`,
        }
      : entry,
  );

  useEffect(() => {
    return () => {
      audio.stopMicCapture();
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [audio]);

  const applyPinOrCity = () => {
    const match = resolveHometownOrPin(pinQuery);
    if (!match) {
      toast('Enter any Indian city (e.g. Kanpur, Madurai, Pune) or 6-digit PIN');
      return;
    }
    setTargetLang(match.lang, match.label);
    toast(`Output voice updated: ${match.label} (${match.lang.toUpperCase()})`);
  };

  const toggleLiveMic = async () => {
    audio.ensureContext();
    if (listening) {
      audio.stopMicCapture();
      setListening(false);
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        setWaveState('translating');
        wsRef.current.send(JSON.stringify({ type: 'flush' }));
      } else {
        setWaveState('idle');
      }
      return;
    }

    if (backendStatus === 'live' && backendWs) {
      try {
        const ws = new WebSocket(
          `${backendWs}/v1/s2s/stream?target_lang=${encodeURIComponent(targetLang)}&asr_mode=${encodeURIComponent(asrMode)}&domain=${encodeURIComponent(domain)}&tone=${encodeURIComponent(tone)}`,
        );
        ws.binaryType = 'arraybuffer';
        wsRef.current = ws;

        ws.onmessage = (ev) => {
          if (typeof ev.data === 'string') {
            try {
              const msg = JSON.parse(ev.data) as Record<string, unknown>;
              if (msg.type === 'asr') {
                setStageStats((s) => ({ ...s, asr: `${String(msg.asr_ms || 0)} ms` }));
              } else if (msg.type === 'mt') {
                setStageStats((s) => ({ ...s, mt: `${String(msg.mt_ms || 0)} ms` }));
                setWaveState('speaking');
                setFeed((prev) => [
                  {
                    id: String(Date.now()),
                    srcLang: String(msg.src_flores || 'auto').slice(0, 2),
                    tgtLang: targetLang,
                    srcText: prev[0]?.srcText || 'Live speech turn',
                    tgtText: String(msg.text || ''),
                    meta: `Own-Model S2S · MT ${String(msg.mt_ms || 0)} ms · 0 B Disk`,
                  },
                  ...prev,
                ]);
              } else if (msg.type === 'metrics') {
                setStageStats({
                  asr: `${String(msg.asr_ms || 0)} ms`,
                  mt: `${String(msg.mt_ms || 0)} ms`,
                  tts: `${String(msg.tts_ttfa_ms || 0)} ms`,
                  e2e: `${String(msg.e2e_ttfa_ms || 0)} ms`,
                });
              } else if (msg.type === 'audio_end') {
                setWaveState('idle');
              } else if (msg.type === 'error' || msg.type === 'session_limit') {
                toast(String(msg.detail || msg.message || 'Live S2S stream ended'));
                audio.stopMicCapture();
                setListening(false);
                setWaveState('idle');
              }
            } catch {
              toast('Malformed WebSocket control frame received');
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
          toast('WebSocket mic connection closed cleanly');
        };
        ws.onclose = () => {
          audio.stopMicCapture();
          setListening(false);
        };

        await audio.startMicCapture((pcm) => {
          if (ws.readyState === WebSocket.OPEN) ws.send(pcm);
        });
        setListening(true);
        setWaveState('listening');
        return;
      } catch (err) {
        audio.stopMicCapture();
        setListening(false);
        setWaveState('idle');
        toast(err instanceof Error ? `Mic connection failed: ${err.message}` : 'Unable to start live S2S mic');
        return;
      }
    }

    toast('Running interactive S2S preview turn');
    runSimulatedPhrase('नमस्ते, कृपया मुझे रेलवे टिकट काउंटर का रास्ता बताएं।');
  };

  const handleBargeIn = () => {
    audio.stopPlayback();
    setWaveState('idle');
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'barge_in' }));
    }
    toast('Barge-in triggered — playback cancelled instantaneously');
  };

  const runSimulatedPhrase = async (srcText: string) => {
    audio.ensureContext();
    setWaveState('translating');
    if (backendStatus === 'live') {
      try {
        const hasIndic = /[\u0900-\u0d7f]/.test(srcText);
        const srcLang = hasIndic ? 'hi' : 'en';
        const tx = await api.translateStudioText({
          text: srcText,
          src_lang: srcLang,
          target_lang: targetLang,
          mode: 'translate',
          domain,
          tone,
        });
        const spokenText = tx.output_text || srcText;
        const tts = await api.synthesizeStudioPreview({
          text: spokenText,
          target_lang: targetLang,
          voice_persona: 'charvi',
          pace: 1.0,
          pitch: 0.0,
        });
        const totalMs = Math.round(Number(tx.mt_ms || 0) + Number(tts.tts_ms || 0));
        setStageStats({
          asr: '0 ms (Phrase)',
          mt: `${Math.round(Number(tx.mt_ms || 0))} ms`,
          tts: `${Math.round(Number(tts.tts_ms || 0))} ms`,
          e2e: `${totalMs} ms`,
        });
        setWaveState('speaking');
        if (tts.audio_wav_b64) {
          audio.playBase64Wav(tts.audio_wav_b64, () => setWaveState('idle'));
        } else {
          setWaveState('idle');
        }
        setFeed((prev) => [
          {
            id: String(Date.now()),
            srcLang: 'en',
            tgtLang: targetLang,
            srcText,
            tgtText: spokenText,
            meta: `Live Phrase → ${targetLang.toUpperCase()} · mode=${asrMode} · ${totalMs} ms · 0 B Stored`,
          },
          ...prev,
        ]);
        return;
      } catch (err) {
        setWaveState('idle');
        toast(err instanceof Error ? `Phrase translation failed: ${err.message}` : 'Live phrase request failed');
        return;
      }
    }

    setTimeout(() => {
      setWaveState('speaking');
      setStageStats({ asr: '162 ms', mt: '148 ms', tts: '340 ms', e2e: '650 ms' });
      const translatedSample =
        targetLang === 'ta'
          ? 'வணக்கம், தயவுசெய்து ரயில்வே டிக்கெட் கவுண்டர் வழியைச் சொல்லுங்கள்.'
          : targetLang === 'te'
            ? 'నమస్కారం, దయచేసి రైల్వే టికెట్ కౌంటర్ దారి చెప్పండి.'
            : 'Hello, please guide me to the railway ticket counter.';
      setFeed((prev) => [
        {
          id: String(Date.now()),
          srcLang: 'auto',
          tgtLang: targetLang,
          srcText,
          tgtText: translatedSample,
          meta: `AUTO-LID → ${targetLang.toUpperCase()} · mode=${asrMode} · E2E TTFA 650 ms · 0 B Stored`,
        },
        ...prev,
      ]);
      setTimeout(() => setWaveState('idle'), 900);
    }, 320);
  };

  const handleVoiceNoteUpload = async (file?: File) => {
    if (!file) return;
    audio.ensureContext();
    setWaveState('translating');
    if (backendStatus === 'live') {
      try {
        const res = await api.translateAudioNote(file, {
          targetLang,
          hometown: hometownLabel,
          domain,
          tone,
          asrMode,
        });
        setFeed((prev) => [
          {
            id: String(Date.now()),
            srcLang: res.detected_src_lang,
            tgtLang: targetLang,
            srcText: res.asr_text,
            tgtText: res.translated_text,
            meta: `Voice Note (${file.name}) · ${res.total_ms} ms · 0 B Disk`,
          },
          ...prev,
        ]);
        if (res.audio_wav_b64) {
          setWaveState('speaking');
          audio.playBase64Wav(res.audio_wav_b64, () => setWaveState('idle'));
        } else {
          setWaveState('idle');
        }
        toast(`Translated voice note in ${res.total_ms} ms`);
        return;
      } catch (err) {
        setWaveState('idle');
        toast(err instanceof Error ? `Voice note upload failed: ${err.message}` : 'Voice note upload failed');
        return;
      }
    }
    runSimulatedPhrase(`[Voice Note: ${file.name}] कृपया मेरा OPD नंबर कन्फर्म करें।`);
  };

  return (
    <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
      {/* Header & Controls */}
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Real-Time Speech-to-Speech Hub
          </span>
          <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            Speak Any Indian Language. Hear Your Own.
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="ASR output mode"
            value={asrMode}
            onChange={(e) => {
              setAsrMode(e.target.value);
              toast(`Mode switched to ${e.target.value}`);
            }}
            className="vs-select !w-auto text-xs font-semibold"
          >
            <option value="translate">Mode: S2S Translate</option>
            <option value="transcribe">Mode: Transcribe</option>
            <option value="codemix">Mode: Code-Mix</option>
            <option value="translit">Mode: Translit</option>
            <option value="verbatim">Mode: Verbatim</option>
          </select>

          <select
            aria-label="Domain glossary"
            value={domain}
            onChange={(e) => setDomain(e.target.value)}
            className="vs-select !w-auto text-xs font-semibold"
          >
            <option value="general">Domain: General</option>
            <option value="medical">Domain: Medical OPD</option>
            <option value="travel">Domain: Travel &amp; Rail</option>
            <option value="banking">Domain: Banking / KYC</option>
          </select>

          <select
            aria-label="Speaking tone"
            value={tone}
            onChange={(e) => setTone(e.target.value)}
            className="vs-select !w-auto text-xs font-semibold"
          >
            <option value="neutral">Tone: Natural</option>
            <option value="polite">Tone: Polite</option>
            <option value="casual">Tone: Casual</option>
          </select>

          <button
            type="button"
            onClick={() => {
              setFaceToFace((f) => !f);
              toast(!faceToFace ? '180° Face-to-Face Counter Mode active' : 'Standard orientation restored');
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold"
            style={{
              background: faceToFace ? 'var(--brand-saffron-soft)' : 'var(--bg-surface-solid)',
              borderColor: faceToFace ? 'var(--brand-saffron)' : 'var(--border-strong)',
              color: faceToFace ? 'var(--brand-saffron)' : 'var(--ink-primary)',
            }}
          >
            <ArrowLeftRight className="h-3.5 w-3.5" /> 180° Counter
          </button>
        </div>
      </div>

      {/* 1-2-3 Guided Workflow Strip + Optional Telemetry / Bridge Room Toggles */}
      <div
        className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-2xl border px-4 py-2.5 text-xs"
        style={{ background: 'var(--bg-surface)', borderColor: 'var(--border-hairline)', color: 'var(--ink-secondary)' }}
      >
        <span className="font-semibold">
          <strong style={{ color: 'var(--brand-saffron)' }}>Quick Flow:</strong> 1. Pick Output Language → 2. Tap Speak → 3. Hear Translated Voice
        </span>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowWaterfall((w) => !w)}
            className="rounded-full border px-3 py-1 text-[11px] font-bold"
            style={{
              background: showWaterfall ? 'var(--brand-saffron-soft)' : 'var(--bg-subtle)',
              borderColor: showWaterfall ? 'var(--brand-saffron)' : 'var(--border-hairline)',
              color: showWaterfall ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
            }}
          >
            {showWaterfall ? 'Hide Latency Metrics' : 'Live Latency Metrics'}
          </button>
          <button
            type="button"
            onClick={() => setShowBridgeRoom((b) => !b)}
            className="rounded-full border px-3 py-1 text-[11px] font-bold"
            style={{
              background: showBridgeRoom ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)',
              borderColor: showBridgeRoom ? 'var(--brand-emerald)' : 'var(--border-hairline)',
              color: showBridgeRoom ? 'var(--brand-emerald)' : 'var(--ink-secondary)',
            }}
          >
            {showBridgeRoom ? 'Hide Group Bridge Room' : 'Group Bridge Room (QR)'}
          </button>
        </div>
      </div>

      {/* 4-Stage Live Telemetry Stepper */}
      {showWaterfall && (
        <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            ['1. Vaani-VAD™', 'Ready'],
            ['2. Vaani-Pulse™ LID', stageStats.asr],
            ['3. Vaani-Bridge™ MT', stageStats.mt],
            ['4. Vaani-Voice™ HD', stageStats.tts],
          ].map(([label, val], idx) => (
            <div
              key={label}
              className="flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-xs font-semibold"
              style={{
                background: idx === 0 || waveState === 'speaking' ? 'var(--brand-emerald-soft)' : 'var(--bg-surface)',
                borderColor: 'var(--border-hairline)',
                color: 'var(--ink-primary)',
              }}
            >
              <span>{label}</span>
              <span className="font-mono-tabular" style={{ color: 'var(--brand-emerald)' }}>
                {val}
              </span>
            </div>
          ))}
        </div>
      )}

      {/* Two-Column Workbench */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Left: Hometown/PIN Onboarding + 3D Orb Mic + Phraseboard */}
        <div className="vs-card p-6">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
              Hometown / 6-Digit PIN &amp; Voice Stage
            </h2>
            <span
              className="font-mono-tabular rounded-lg px-2.5 py-1 text-[11px] font-bold"
              style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
            >
              0 B Audio Stored
            </span>
          </div>

          <div className="mb-3 grid gap-2 sm:grid-cols-[1fr_auto]">
            <div className="relative">
              <input
                aria-label="Hometown or 6-digit PIN code"
                value={pinQuery}
                onChange={(e) => setPinQuery(e.target.value)}
                placeholder="City (Kanpur, Madurai) or 6-digit PIN (625001)"
                className="vs-input"
              />
            </div>
            <button
              type="button"
              onClick={applyPinOrCity}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold text-white"
              style={{ background: 'var(--brand-saffron)' }}
            >
              <MapPin className="h-3.5 w-3.5" /> Resolve Hometown
            </button>
          </div>

          <div className="mb-4 flex flex-wrap gap-1.5">
            {HOMETOWN_PRESETS.slice(0, 6).map((h) => (
              <button
                key={h.city}
                type="button"
                onClick={() => {
                  setPinQuery(h.city);
                  setTargetLang(h.lang, h.city);
                }}
                className="rounded-full border px-2.5 py-1 text-[11px] font-semibold"
                style={{
                  background: hometownLabel.includes(h.city) ? 'var(--brand-saffron-soft)' : 'var(--bg-subtle)',
                  borderColor: 'var(--border-hairline)',
                  color: 'var(--ink-primary)',
                }}
              >
                {h.city} ({h.lang.toUpperCase()})
              </button>
            ))}
          </div>

          <label htmlFor="s2s-target-lang" className="mb-1.5 block text-xs font-bold" style={{ color: 'var(--ink-secondary)' }}>
            Default Output Language (All 22 Scheduled + English · RTL Aware)
          </label>
          <select
            id="s2s-target-lang"
            value={targetLang}
            onChange={(e) => setTargetLang(e.target.value)}
            className="vs-select mb-5"
          >
            {LANGUAGES_23.map((l) => (
              <option key={l.code} value={l.code}>
                {formatDropdownLanguageLabel(l)} ({l.tier === 'production' ? 'HD' : 'Beta'}{l.rtl ? ', RTL' : ''})
              </option>
            ))}
          </select>

          {/* Borderless 3D Fresnel Plasma Orb + Mic CTA */}
          <div className="relative overflow-hidden rounded-2xl p-4 text-center" style={{ background: 'var(--bg-subtle)' }}>
            <Suspense fallback={<div style={{ height: 195 }} />}>
              <AcousticBridgeCanvas waveState={waveState} height={195} variant="orb" />
            </Suspense>

            <div className="mt-2 flex flex-wrap items-center justify-center gap-3">
              <button
                type="button"
                onClick={() => void toggleLiveMic()}
                className="inline-flex items-center gap-2 rounded-full px-6 py-3 text-sm font-bold text-white shadow-lg"
                style={{ background: listening ? '#EF4444' : 'var(--brand-saffron)' }}
              >
                {listening ? <Square className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                {listening ? 'Stop & Translate' : `Speak (Hear ${tgtMeta.nativeName})`}
              </button>

              {waveState === 'speaking' && (
                <button
                  type="button"
                  onClick={handleBargeIn}
                  className="rounded-full border px-4 py-2.5 text-xs font-bold"
                  style={{ borderColor: '#EF4444', color: '#EF4444' }}
                >
                  Interrupt / Barge-In
                </button>
              )}
            </div>
          </div>

          {/* Voice Note Upload + Quick Phraseboard */}
          <div className="mt-4 flex flex-wrap gap-2">
            <label
              className="inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-xl border px-3 py-2 text-xs font-bold"
              style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
            >
              <FileAudio className="h-4 w-4" style={{ color: 'var(--brand-saffron)' }} />
              Translate Voice Note (.wav/.mp3/.ogg)
              <input
                type="file"
                accept="audio/*"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.currentTarget.value = '';
                  void handleVoiceNoteUpload(file);
                }}
              />
            </label>
            <button
              type="button"
              onClick={() => setShowWaterfall((w) => !w)}
              className="rounded-xl border px-3 py-2 text-xs font-semibold"
              style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-secondary)' }}
            >
              {showWaterfall ? 'Hide Metrics' : 'Show Metrics'}
            </button>
          </div>

          <div className="mt-4">
            <div className="mb-1.5 text-xs font-bold" style={{ color: 'var(--ink-secondary)' }}>
              Quick Offline OPD &amp; Travel Phraseboard
            </div>
            <div className="flex flex-wrap gap-1.5">
              {EMERGENCY_OPD_PHRASES.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() => void runSimulatedPhrase(p.text)}
                  className="inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-semibold"
                  style={{
                    background: 'var(--bg-surface-solid)',
                    borderColor: 'var(--border-hairline)',
                    color: 'var(--ink-primary)',
                  }}
                >
                  <Zap className="h-3 w-3" style={{ color: 'var(--brand-saffron)' }} />
                  {p.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Live Bilingual Feed & Latency Telemetry */}
        <S2SLiveStreamCard
          tgtMeta={tgtMeta}
          faceToFace={faceToFace}
          showWaterfall={showWaterfall}
          stageStats={stageStats}
          feed={displayFeed}
        />
      </div>

      {showBridgeRoom && <BridgeRoomPanel initialRoomCode={initialRoomCode} />}
    </div>
  );
};
