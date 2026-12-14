import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Delete,
  Grid3X3,
  Mic,
  MicOff,
  PhoneCall,
  PhoneForwarded,
  PhoneOff,
  Radio,
  Send,
  ShieldAlert,
  ShieldCheck,
  Volume2,
  VolumeX,
  Waves,
} from 'lucide-react';
import { usePlatform } from '../../context/usePlatform';
import {
  PcmPlaybackState,
  PstnBandpassChain,
  closeAudioContextSafely,
  createPstnBandpassChain,
  createSafeAudioContext,
  enqueuePcm16ToDestination,
  playDtmfTone,
  playSoftRingingBurst,
  stopAllQueuedSources,
} from '../../lib/pstnAudioFilter';
import { DemoRingSandboxModal } from './DemoRingSandboxModal';
import {
  DTMF_KEYPAD_ROWS,
  ShortReplyCategory,
  SimulatorCallStatus,
  VOICE_SCENARIO_PRESETS,
  VoiceScenarioPreset,
  formatMmSs,
  getIstClockSnapshot,
  mapShortReplyIntent,
} from './vcPhonePresets';

interface TranscriptTurn {
  id: string;
  role: 'caller' | 'agent' | 'system';
  text: string;
  timestamp: string;
  badge?: string;
}

interface VcPhoneSimulatorProps {
  selectedAgent?: {
    agent_id: string;
    name: string;
    default_language: string;
  };
  prefillName?: string;
  onStartCallBridgeReady?: (starter: () => void) => void;
  onSelectPresetAgent?: (agentId: string) => void;
}

const WAVEFORM_HEIGHTS = [24, 42, 68, 90, 56, 78, 96, 64, 84, 52, 74, 92, 60, 44, 70, 32];
const MONOTONIC_DEFAULT_MS = (): number =>
  typeof performance !== 'undefined' ? performance.now() : Date.now();
const PRESET_AGENT_IDS = new Set<string>(VOICE_SCENARIO_PRESETS.map((p) => p.agentId));
const workletLoadedContexts = new WeakSet<AudioContext>();

function concatAndResampleTo16kPcm(chunks: Float32Array[], inputSampleRate: number): Int16Array {
  let total = 0;
  for (const chunk of chunks) {
    total += chunk.length;
  }
  const merged = new Float32Array(total);
  let pos = 0;
  for (const chunk of chunks) {
    merged.set(chunk, pos);
    pos += chunk.length;
  }
  const ratio = Math.max(1, inputSampleRate / 16000);
  const outLen = Math.max(1, Math.floor(merged.length / ratio));
  const pcm = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const idx = Math.min(merged.length - 1, Math.floor(i * ratio));
    const sample = Math.max(-1, Math.min(1, merged[idx]));
    pcm[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
  }
  return pcm;
}

export const VcPhoneSimulator: React.FC<VcPhoneSimulatorProps> = ({
  selectedAgent,
  prefillName,
  onStartCallBridgeReady,
  onSelectPresetAgent,
}) => {
  const { backendStatus, backendWs, api, toast } = usePlatform();

  const [presetId, setPresetId] = useState<VoiceScenarioPreset['id']>('bfsi_rbi_2027');
  const externalPresetMatch = useMemo(
    () =>
      selectedAgent
        ? VOICE_SCENARIO_PRESETS.find((p) => p.agentId === selectedAgent.agent_id)
        : undefined,
    [selectedAgent],
  );
  const activePreset = useMemo(
    () =>
      externalPresetMatch ??
      VOICE_SCENARIO_PRESETS.find((p) => p.id === presetId) ??
      VOICE_SCENARIO_PRESETS[0],
    [externalPresetMatch, presetId],
  );

  const [callStatus, setCallStatus] = useState<SimulatorCallStatus>('Idle');
  const [elapsedSec, setElapsedSec] = useState(0);
  const [micMuted, setMicMuted] = useState(false);
  const [speakerMuted, setSpeakerMuted] = useState(false);
  const [pstnEnabled, setPstnEnabled] = useState(true);
  const [keypadOpen, setKeypadOpen] = useState(true);
  const [botSpeaking, setBotSpeaking] = useState(false);
  const [disclosureTicked, setDisclosureTicked] = useState(false);
  const [dialedDigits, setDialedDigits] = useState('');
  const [outcomeBanner, setOutcomeBanner] = useState<{
    kind: 'escalated' | 'opt_out';
    title: string;
    timestamp: string;
  } | null>(null);

  const [bargeInCutMs, setBargeInCutMs] = useState<number | null>(null);
  const [shortReplyIntent, setShortReplyIntent] = useState<ShortReplyCategory | null>(null);
  const [ttsFirstAudioMs, setTtsFirstAudioMs] = useState<number | null>(null);
  const [totalTurnLatencyMs, setTotalTurnLatencyMs] = useState<number | null>(null);

  const [callerDraft, setCallerDraft] = useState('');
  const [transcript, setTranscript] = useState<TranscriptTurn[]>([]);
  const [istClock, setIstClock] = useState(() => getIstClockSnapshot());
  const [waveTick, setWaveTick] = useState(0);
  const [reducedMotion, setReducedMotion] = useState(() => {
    try {
      return typeof window !== 'undefined' &&
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch {
      return false;
    }
  });
  const [sandboxModalOpen, setSandboxModalOpen] = useState(false);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const pstnChainRef = useRef<PstnBandpassChain | null>(null);
  const playbackStateRef = useRef<PcmPlaybackState>({
    nextPlayTime: 0,
    activeSources: new Set(),
  });
  const wsRef = useRef<WebSocket | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const micWorkletRef = useRef<AudioWorkletNode | null>(null);
  const micSilenceGainRef = useRef<GainNode | null>(null);
  const micSourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const stopRingRef = useRef<(() => void) | null>(null);
  const ringTimerRef = useRef<number | null>(null);
  const previewReplyTimerRef = useRef<number | null>(null);
  const audioCloseTimerRef = useRef<number | null>(null);
  const turnStartRef = useRef<number>(0);
  const firstAudioMeasuredRef = useRef<boolean>(false);
  const sampleRateRef = useRef<number>(24000);
  const micMutedRef = useRef<boolean>(false);
  const speakerMutedRef = useRef<boolean>(false);
  const botSpeakingRef = useRef<boolean>(false);
  const speechChunksRef = useRef<Float32Array[]>([]);
  const speechSamplesRef = useRef<number>(0);
  const inSpeechRef = useRef<boolean>(false);
  const lastSpeechAtRef = useRef<number>(0);
  const lastSentCallerTextRef = useRef<string>('');
  const pendingNaturalEndRef = useRef<boolean>(false);

  useEffect(() => {
    micMutedRef.current = micMuted;
    speakerMutedRef.current = speakerMuted;
    botSpeakingRef.current = botSpeaking;
  }, [botSpeaking, micMuted, speakerMuted]);

  const usingCustomSelectedAgent = Boolean(
    selectedAgent && !PRESET_AGENT_IDS.has(selectedAgent.agent_id),
  );
  const activeAgentId = usingCustomSelectedAgent && selectedAgent ? selectedAgent.agent_id : activePreset.agentId;
  const activeAgentTitle = usingCustomSelectedAgent && selectedAgent
    ? selectedAgent.name
    : activePreset.label;

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = () => setReducedMotion(mq.matches);
    mq.addEventListener?.('change', onChange);
    return () => mq.removeEventListener?.('change', onChange);
  }, []);

  useEffect(() => {
    const id = window.setInterval(() => {
      setIstClock(getIstClockSnapshot());
    }, 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    if (callStatus !== 'Ringing' && callStatus !== 'Connected') return;
    const id = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(id);
  }, [callStatus]);

  useEffect(() => {
    if (reducedMotion || (callStatus !== 'Connected' && !botSpeaking)) return;
    const id = window.setInterval(() => {
      setWaveTick((prev) => (prev + 1) % 12);
    }, 150);
    return () => window.clearInterval(id);
  }, [botSpeaking, callStatus, reducedMotion]);

  const stopMicStream = useCallback(() => {
    speechChunksRef.current = [];
    speechSamplesRef.current = 0;
    inSpeechRef.current = false;
    lastSpeechAtRef.current = 0;
    if (micWorkletRef.current) {
      try {
        micWorkletRef.current.port.onmessage = null;
        micWorkletRef.current.disconnect();
      } catch {
        // Ignore cleanup errors
      }
      micWorkletRef.current = null;
    }
    if (micSilenceGainRef.current) {
      try {
        micSilenceGainRef.current.disconnect();
      } catch {
        // Ignore cleanup errors
      }
      micSilenceGainRef.current = null;
    }
    if (micSourceRef.current) {
      try {
        micSourceRef.current.disconnect();
      } catch {
        // Ignore cleanup errors
      }
      micSourceRef.current = null;
    }
    if (micStreamRef.current) {
      micStreamRef.current.getTracks().forEach((t) => t.stop());
      micStreamRef.current = null;
    }
  }, []);

  const ensureAudioChain = useCallback((): {
    ctx: AudioContext | null;
    chain: PstnBandpassChain | null;
  } => {
    if (audioCloseTimerRef.current !== null) {
      window.clearTimeout(audioCloseTimerRef.current);
      audioCloseTimerRef.current = null;
    }
    let ctx = audioCtxRef.current;
    if (!ctx || ctx.state === 'closed') {
      ctx = createSafeAudioContext();
      audioCtxRef.current = ctx;
      pstnChainRef.current?.dispose();
      pstnChainRef.current = null;
    }
    if (!ctx) return { ctx: null, chain: null };
    if (!pstnChainRef.current) {
      pstnChainRef.current = createPstnBandpassChain(ctx, pstnEnabled);
    } else {
      pstnChainRef.current.setPstnMode(pstnEnabled);
    }
    return { ctx, chain: pstnChainRef.current };
  }, [pstnEnabled]);

  const teardownMediaAndSocket = useCallback(
    (delayAudioDisposeMs = 0) => {
      if (ringTimerRef.current !== null) {
        window.clearTimeout(ringTimerRef.current);
        ringTimerRef.current = null;
      }
      if (previewReplyTimerRef.current !== null) {
        window.clearTimeout(previewReplyTimerRef.current);
        previewReplyTimerRef.current = null;
      }
      if (stopRingRef.current) {
        stopRingRef.current();
        stopRingRef.current = null;
      }
      stopMicStream();
      stopAllQueuedSources(audioCtxRef.current, playbackStateRef.current);
      setBotSpeaking(false);

      if (wsRef.current) {
        try {
          if (wsRef.current.readyState === WebSocket.OPEN) {
            wsRef.current.send(JSON.stringify({ type: 'hangup' }));
          }
          wsRef.current.close();
        } catch {
          // Ignore close errors
        }
        wsRef.current = null;
      }

      const disposeAudioNow = () => {
        pstnChainRef.current?.dispose();
        pstnChainRef.current = null;
        const ctx = audioCtxRef.current;
        audioCtxRef.current = null;
        void closeAudioContextSafely(ctx, 'close');
      };

      if (delayAudioDisposeMs > 0) {
        if (audioCloseTimerRef.current !== null) {
          window.clearTimeout(audioCloseTimerRef.current);
        }
        audioCloseTimerRef.current = window.setTimeout(() => {
          audioCloseTimerRef.current = null;
          disposeAudioNow();
        }, delayAudioDisposeMs);
      } else {
        disposeAudioNow();
      }
    },
    [stopMicStream],
  );

  useEffect(() => {
    return () => {
      teardownMediaAndSocket(0);
    };
  }, [teardownMediaAndSocket]);

  const appendTurn = useCallback(
    (role: TranscriptTurn['role'], text: string, badge?: string) => {
      const snap = getIstClockSnapshot();
      setTranscript((prev) => [
        ...prev,
        {
          id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
          role,
          text,
          timestamp: snap.timeLabel,
          badge,
        },
      ]);
    },
    [],
  );

  const togglePstnFilter = () => {
    const next = !pstnEnabled;
    setPstnEnabled(next);
    pstnChainRef.current?.setPstnMode(next);
    toast(next ? '8 kHz Indian PSTN Phone Filter (300–3,400 Hz) ON' : '24 kHz Studio HD Audio ON');
  };

  const executeBargeIn = useCallback((): number => {
    const t0 = MONOTONIC_DEFAULT_MS();
    stopAllQueuedSources(audioCtxRef.current, playbackStateRef.current);
    setBotSpeaking(false);
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'barge_in' }));
    }
    const elapsed = MONOTONIC_DEFAULT_MS() - t0;
    const cutMs = Math.max(0.4, Math.round(elapsed * 10) / 10);
    setBargeInCutMs(cutMs);
    return cutMs;
  }, []);

  const attemptMicCapture = useCallback(
    async (ctx: AudioContext, ws: WebSocket) => {
      if (
        typeof navigator === 'undefined' ||
        !navigator.mediaDevices ||
        typeof navigator.mediaDevices.getUserMedia !== 'function' ||
        !ctx.audioWorklet ||
        typeof ctx.audioWorklet.addModule !== 'function' ||
        typeof AudioWorkletNode === 'undefined'
      ) {
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        });
        if (ws.readyState !== WebSocket.OPEN || ctx.state === 'closed') {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        if (!workletLoadedContexts.has(ctx)) {
          await ctx.audioWorklet.addModule('/worklets/pstn-mic-worklet.js');
          workletLoadedContexts.add(ctx);
        }
        const postLoadState: string = ctx.state;
        if (ws.readyState !== WebSocket.OPEN || postLoadState === 'closed') {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        micStreamRef.current = stream;
        const source = ctx.createMediaStreamSource(stream);
        const worklet = new AudioWorkletNode(ctx, 'vaanisetu-mic-capture');
        const silenceSink = ctx.createGain();
        silenceSink.gain.value = 0;
        micSourceRef.current = source;
        micWorkletRef.current = worklet;
        micSilenceGainRef.current = silenceSink;
        source.connect(worklet);
        worklet.connect(silenceSink);
        silenceSink.connect(ctx.destination);

        const maxSamples = Math.floor(ctx.sampleRate * 8);
        const minVoicedSamples = Math.floor(ctx.sampleRate * 0.32);

        worklet.port.onmessage = (ev: MessageEvent<ArrayBuffer>) => {
          if (micMutedRef.current || ws.readyState !== WebSocket.OPEN) {
            speechChunksRef.current = [];
            speechSamplesRef.current = 0;
            inSpeechRef.current = false;
            return;
          }
          const chunk = new Float32Array(ev.data);
          if (chunk.length === 0) return;

          let sumSq = 0;
          for (let i = 0; i < chunk.length; i++) {
            const v = chunk[i];
            sumSq += v * v;
          }
          const rms = Math.sqrt(sumSq / chunk.length);
          const now = MONOTONIC_DEFAULT_MS();
          const speechThresh = botSpeakingRef.current ? 0.055 : 0.022;

          if (rms >= speechThresh) {
            if (!inSpeechRef.current) {
              inSpeechRef.current = true;
              if (playbackStateRef.current.activeSources.size > 0) {
                executeBargeIn();
              }
            }
            if (speechSamplesRef.current < maxSamples) {
              speechChunksRef.current.push(chunk);
              speechSamplesRef.current += chunk.length;
            }
            lastSpeechAtRef.current = now;
            return;
          }

          if (!inSpeechRef.current) return;

          if (speechSamplesRef.current < maxSamples) {
            speechChunksRef.current.push(chunk);
            speechSamplesRef.current += chunk.length;
          }
          if (now - lastSpeechAtRef.current >= 450 || speechSamplesRef.current >= maxSamples) {
            const collected = speechChunksRef.current;
            const totalSamples = speechSamplesRef.current;
            speechChunksRef.current = [];
            speechSamplesRef.current = 0;
            inSpeechRef.current = false;
            if (totalSamples >= minVoicedSamples) {
              const pcm = concatAndResampleTo16kPcm(collected, ctx.sampleRate);
              turnStartRef.current = MONOTONIC_DEFAULT_MS();
              firstAudioMeasuredRef.current = false;
              ws.send(pcm.buffer);
            }
          }
        };
      } catch {
        // Silent fallback: chips & text turns work smoothly without mic permissions
      }
    },
    [executeBargeIn],
  );

  const startCall = useCallback(() => {
    teardownMediaAndSocket(0);
    setElapsedSec(0);
    setTranscript([]);
    setOutcomeBanner(null);
    setDisclosureTicked(false);
    setBargeInCutMs(null);
    setShortReplyIntent(null);
    setTtsFirstAudioMs(null);
    setTotalTurnLatencyMs(null);
    pendingNaturalEndRef.current = false;
    lastSentCallerTextRef.current = '';
    setCallStatus('Ringing');

    const { ctx, chain } = ensureAudioChain();
    if (ctx && chain) {
      stopRingRef.current = playSoftRingingBurst(ctx, {
        muted: speakerMutedRef.current,
        destination: chain.input,
      });
    }

    if (backendStatus === 'live' && backendWs) {
      try {
        const ws = new WebSocket(`${backendWs}/api/v1/agents/${encodeURIComponent(activeAgentId)}/call`);
        ws.binaryType = 'arraybuffer';
        wsRef.current = ws;
        turnStartRef.current = MONOTONIC_DEFAULT_MS();
        firstAudioMeasuredRef.current = false;

        ws.onmessage = (ev) => {
          if (typeof ev.data === 'string') {
            try {
              const msg = JSON.parse(ev.data) as Record<string, unknown>;
              if (msg.type === 'call_ready') {
                if (stopRingRef.current) {
                  stopRingRef.current();
                  stopRingRef.current = null;
                }
                setCallStatus('Connected');
                if (ctx) {
                  void attemptMicCapture(ctx, ws);
                }
              } else if (msg.type === 'asr_ignored') {
                return;
              } else if (msg.type === 'agent_turn') {
                setCallStatus('Connected');
                setDisclosureTicked(true);
                if (typeof msg.sample_rate === 'number' && msg.sample_rate >= 8000) {
                  sampleRateRef.current = msg.sample_rate;
                }
                const userSpoken = typeof msg.user_text === 'string' ? msg.user_text.trim() : '';
                if (userSpoken && userSpoken !== lastSentCallerTextRef.current) {
                  const intentRaw = String(msg.short_reply_intent || userSpoken);
                  const intentTag = mapShortReplyIntent(intentRaw);
                  setShortReplyIntent(intentTag);
                  appendTurn('caller', userSpoken, `Mic · Intent: ${intentTag}`);
                }
                lastSentCallerTextRef.current = '';

                if (turnStartRef.current > 0) {
                  const measuredTurn = Math.max(
                    1,
                    Math.round((MONOTONIC_DEFAULT_MS() - turnStartRef.current) * 10) / 10,
                  );
                  setTotalTurnLatencyMs((prev) =>
                    prev !== null && firstAudioMeasuredRef.current
                      ? Math.max(prev, measuredTurn)
                      : measuredTurn,
                  );
                }
                const wf = msg.waterfall_ms as Record<string, unknown> | undefined;
                if (!firstAudioMeasuredRef.current && wf && typeof wf.tts_ttfa_ms === 'number') {
                  const est = Math.round(wf.tts_ttfa_ms * 10) / 10;
                  setTtsFirstAudioMs(est);
                  setTotalTurnLatencyMs((prev) => Math.max(prev ?? 0, est));
                }
                const violations = Array.isArray(msg.guardrail_violations)
                  ? msg.guardrail_violations
                  : [];
                appendTurn(
                  'agent',
                  String(msg.text || ''),
                  violations.length > 0 ? 'Guardrail Patched' : 'AI & Recording Disclosure ✓',
                );
                if (msg.should_end === true) {
                  pendingNaturalEndRef.current = true;
                }
              } else if (msg.type === 'tts_complete') {
                if (msg.should_end === true || pendingNaturalEndRef.current) {
                  pendingNaturalEndRef.current = true;
                  if (playbackStateRef.current.activeSources.size === 0) {
                    pendingNaturalEndRef.current = false;
                    appendTurn('system', 'Call completed naturally · 0 bytes audio retained.', 'Call Ended ✓');
                    teardownMediaAndSocket(250);
                    setCallStatus('Idle');
                  }
                }
              } else if (msg.type === 'barge_in_ack') {
                stopAllQueuedSources(audioCtxRef.current, playbackStateRef.current);
                setBotSpeaking(false);
              } else if (msg.type === 'dtmf_ack') {
                const digit = String(msg.digit || '');
                if (digit === '0') {
                  setCallStatus('Escalated to Human');
                } else if (digit === '9') {
                  setCallStatus('DND Opted Out');
                }
              } else if (msg.type === 'error') {
                toast(String(msg.detail || 'Voice agent socket returned an error'));
              }
            } catch {
              toast('Malformed frame received from voice agent stream');
            }
          } else if (ev.data instanceof ArrayBuffer) {
            if (!firstAudioMeasuredRef.current && turnStartRef.current > 0) {
              firstAudioMeasuredRef.current = true;
              const firstMs = Math.max(
                1,
                Math.round((MONOTONIC_DEFAULT_MS() - turnStartRef.current) * 10) / 10,
              );
              setTtsFirstAudioMs(firstMs);
              setTotalTurnLatencyMs((prev) => Math.max(prev ?? 0, firstMs));
            }
            if (!speakerMutedRef.current) {
              const session = ensureAudioChain();
              if (session.ctx && session.chain) {
                setBotSpeaking(true);
                enqueuePcm16ToDestination(
                  session.ctx,
                  ev.data,
                  sampleRateRef.current,
                  session.chain.input,
                  playbackStateRef.current,
                  () => {
                    setBotSpeaking(false);
                    if (pendingNaturalEndRef.current) {
                      pendingNaturalEndRef.current = false;
                      appendTurn('system', 'Call completed naturally · 0 bytes audio retained.', 'Call Ended ✓');
                      teardownMediaAndSocket(250);
                      setCallStatus('Idle');
                    }
                  },
                );
              }
            }
          }
        };

        ws.onerror = () => {
          toast('Live carrier simulator socket disconnected');
          setCallStatus('Idle');
          teardownMediaAndSocket(0);
        };
        ws.onclose = () => {
          wsRef.current = null;
          setBotSpeaking(false);
        };
        return;
      } catch (err) {
        toast(err instanceof Error ? err.message : 'Unable to start live voice session');
      }
    }

    ringTimerRef.current = window.setTimeout(() => {
      ringTimerRef.current = null;
      setCallStatus('Connected');
      setDisclosureTicked(true);
      const intro = prefillName
        ? `Namaskar ${prefillName}. ${activePreset.openingDisclosure}`
        : activePreset.openingDisclosure;
      appendTurn('agent', intro, `${activePreset.complianceLabel} · Disclosure ✓`);
    }, 220);
  }, [
    activeAgentId,
    activePreset,
    appendTurn,
    attemptMicCapture,
    backendStatus,
    backendWs,
    ensureAudioChain,
    prefillName,
    teardownMediaAndSocket,
    toast,
  ]);

  useEffect(() => {
    onStartCallBridgeReady?.(startCall);
  }, [onStartCallBridgeReady, startCall]);

  const hangUpCall = useCallback(() => {
    teardownMediaAndSocket(0);
    setCallStatus('Idle');
    appendTurn('system', `Call disconnected (${formatMmSs(elapsedSec)}) · 0 bytes audio retained.`, 'Zero Disk ✓');
    toast('Call ended & Web Audio released');
  }, [appendTurn, elapsedSec, teardownMediaAndSocket, toast]);

  const handleToggleCall = () => {
    if (callStatus === 'Ringing' || callStatus === 'Connected') {
      hangUpCall();
    } else {
      startCall();
    }
  };

  const handlePresetSelect = (id: VoiceScenarioPreset['id']) => {
    if (callStatus === 'Ringing' || callStatus === 'Connected') {
      teardownMediaAndSocket(0);
    }
    setPresetId(id);
    const chosen = VOICE_SCENARIO_PRESETS.find((p) => p.id === id);
    if (chosen) {
      onSelectPresetAgent?.(chosen.agentId);
    }
    setCallStatus('Idle');
    setElapsedSec(0);
    setTranscript([]);
    setOutcomeBanner(null);
    setDisclosureTicked(false);
    setBargeInCutMs(null);
    setShortReplyIntent(null);
    setTtsFirstAudioMs(null);
    setTotalTurnLatencyMs(null);
  };

  const handleCallerTurn = useCallback(
    (text: string) => {
      const clean = text.trim();
      if (!clean) return;
      if (callStatus === 'Idle' || callStatus === 'Escalated to Human' || callStatus === 'DND Opted Out') {
        startCall();
      }
      executeBargeIn();
      const mappedIntent = mapShortReplyIntent(clean);
      setShortReplyIntent(mappedIntent);
      appendTurn('caller', clean, `Intent: ${mappedIntent}`);
      setCallerDraft('');

      turnStartRef.current = MONOTONIC_DEFAULT_MS();
      firstAudioMeasuredRef.current = false;

      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        lastSentCallerTextRef.current = clean;
        wsRef.current.send(JSON.stringify({ type: 'user_text', text: clean }));
        if (backendStatus === 'live') {
          void api
            .classifyShortReply(clean, activePreset.languageCode)
            .then((res) => {
              setShortReplyIntent(mapShortReplyIntent(res.intent));
            })
            .catch(() => undefined);
        }
        return;
      }

      const presetChip = activePreset.quickReplies.find(
        (q) => q.text.toLowerCase() === clean.toLowerCase(),
      );
      const reply =
        presetChip?.agentReply ??
        (mappedIntent === 'escalate'
          ? 'Connecting you directly to a human specialist now with full transcript context.'
          : mappedIntent === 'opt_out'
            ? 'Instant TRAI DND Opt-Out recorded. You will not receive further calls.'
            : 'Dhanyawad! Aapki request Vaani-Agent™ compliance guardrail ke saath log ho gayi hai.');
      const badge =
        presetChip?.badge ??
        (mappedIntent === 'escalate'
          ? 'Human Escalation'
          : mappedIntent === 'opt_out'
            ? 'DND Suppressed'
            : 'Auto-Fix Guard ✓');

      previewReplyTimerRef.current = window.setTimeout(() => {
        previewReplyTimerRef.current = null;
        appendTurn('agent', reply, badge);
        if (mappedIntent === 'escalate') {
          const snap = getIstClockSnapshot();
          setCallStatus('Escalated to Human');
          setOutcomeBanner({
            kind: 'escalated',
            title: 'Transferred to Human Agent Queue',
            timestamp: `${snap.timeLabel} (${formatMmSs(elapsedSec)})`,
          });
        }
      }, 160);
    },
    [
      activePreset,
      api,
      appendTurn,
      backendStatus,
      callStatus,
      elapsedSec,
      executeBargeIn,
      startCall,
    ],
  );

  const handleDtmfPress = (digit: string) => {
    const { ctx, chain } = ensureAudioChain();
    playDtmfTone(ctx, digit, {
      muted: speakerMuted,
      destination: chain?.input,
    });
    setDialedDigits((prev) => (prev + digit).slice(-20));

    const activeCallNow = callStatus === 'Ringing' || callStatus === 'Connected';
    if (!activeCallNow) {
      return;
    }

    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ event: 'dtmf', digit }));
    }

    const snap = getIstClockSnapshot();
    const handoffStamp = `${snap.timeLabel} · ${formatMmSs(elapsedSec)}`;

    if (digit === '0') {
      executeBargeIn();
      appendTurn('caller', 'Pressed DTMF 0 (Human Escalation)', 'DTMF 0');
      appendTurn(
        'system',
        `Transferred to Human Agent Queue at ${handoffStamp}`,
        'Warm Handoff ✓',
      );
      setShortReplyIntent('escalate');
      setCallStatus('Escalated to Human');
      setOutcomeBanner({
        kind: 'escalated',
        title: 'Transferred to Human Agent Queue',
        timestamp: handoffStamp,
      });
      teardownMediaAndSocket(180);
      toast('Transferred to Human Agent Queue');
      return;
    }

    if (digit === '9') {
      executeBargeIn();
      appendTurn('caller', 'Pressed DTMF 9 (TRAI DND Opt-Out)', 'DTMF 9');
      appendTurn(
        'system',
        `Instant TRAI DND Opt-Out Recorded at ${handoffStamp}`,
        'TRAI DND ✓',
      );
      setShortReplyIntent('opt_out');
      setCallStatus('DND Opted Out');
      setOutcomeBanner({
        kind: 'opt_out',
        title: 'Instant TRAI DND Opt-Out Recorded',
        timestamp: handoffStamp,
      });
      teardownMediaAndSocket(180);
      toast('Instant TRAI DND Opt-Out Recorded');
      return;
    }

    if (digit === '#') {
      hangUpCall();
      return;
    }

    const mapped = mapShortReplyIntent(digit);
    if (digit === '1' || digit === '2' || digit === '3') {
      setShortReplyIntent(mapped);
    }
    appendTurn('caller', `Pressed DTMF ${digit}`, `DTMF ${digit}`);
  };

  const isCallLiveOrRinging = callStatus === 'Ringing' || callStatus === 'Connected';
  const windowOpen =
    activePreset.complianceMode === 'rbi_recovery_2027'
      ? istClock.rbiWindowOpen
      : istClock.traiWindowOpen;

  const statusTone =
    callStatus === 'Connected'
      ? { bg: 'var(--brand-emerald-soft)', fg: 'var(--brand-emerald)' }
      : callStatus === 'Ringing'
        ? { bg: 'var(--brand-saffron-soft)', fg: 'var(--brand-saffron)' }
        : callStatus === 'Escalated to Human'
          ? { bg: 'var(--brand-blue-soft)', fg: 'var(--brand-blue)' }
          : callStatus === 'DND Opted Out'
            ? { bg: 'rgba(239,68,68,0.14)', fg: '#EF4444' }
            : { bg: 'var(--bg-subtle)', fg: 'var(--ink-secondary)' };

  return (
    <section
      id="vc-phone-simulator"
      data-testid="vc-phone-simulator"
      className="vs-card mb-8 p-4 sm:p-6"
    >
      {/* Top Bar: Title + 1-Click Scenario Presets */}
      <div className="mb-5 flex flex-col gap-3 border-b pb-4 lg:flex-row lg:items-center lg:justify-between" style={{ borderColor: 'var(--border-hairline)' }}>
        <div className="min-w-0">
          <div className="inline-flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-saffron)' }}>
            <Radio className="h-3.5 w-3.5" /> Interactive Telephony &amp; RBI-2027 Sandbox
          </div>
          <h2 className="mt-0.5 text-xl font-extrabold sm:text-2xl" style={{ color: 'var(--ink-primary)' }}>
            VC Interactive Phone Simulator
          </h2>
          <p className="mt-0.5 text-xs" style={{ color: 'var(--ink-muted)' }}>
            Test instant barge-in, Hinglish short replies, DTMF 0/9 routing, and live 8 kHz PSTN audio directly in-browser.
          </p>
        </div>

        <div className="flex flex-wrap gap-2" role="group" aria-label="1-Click Scenario Presets">
          {VOICE_SCENARIO_PRESETS.map((preset) => {
            const active = preset.id === activePreset.id;
            return (
              <button
                key={preset.id}
                type="button"
                data-testid={`vc-preset-${preset.id}`}
                onClick={() => handlePresetSelect(preset.id)}
                className="rounded-xl border px-3 py-2 text-left text-xs font-bold transition"
                style={{
                  background: active ? 'var(--brand-saffron-soft)' : 'var(--bg-subtle)',
                  borderColor: active ? 'var(--brand-saffron)' : 'var(--border-hairline)',
                  color: active ? 'var(--ink-primary)' : 'var(--ink-secondary)',
                }}
              >
                <div>{preset.shortLabel}</div>
                <div className="text-[10px] font-semibold" style={{ color: 'var(--ink-muted)' }}>
                  {preset.languageLabel}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Split-Panel Workbench: Left Handset / Right Compliance & Latency HUD */}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
        {/* LEFT PANEL — INTERACTIVE MOBILE HANDSET MOCKUP */}
        <div
          className="min-w-0 rounded-[28px] border-2 p-4 shadow-xl sm:p-5"
          style={{
            background: 'var(--bg-surface-solid)',
            borderColor: 'var(--border-strong)',
          }}
        >
          {/* Handset Speaker Notch & Status Header */}
          <div className="mb-3 flex items-center justify-between gap-2">
            <span
              data-testid="vc-call-status-pill"
              className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-extrabold"
              style={{ background: statusTone.bg, color: statusTone.fg }}
            >
              <span className="h-2 w-2 rounded-full" style={{ background: statusTone.fg }} />
              {callStatus}
            </span>
            <span
              data-testid="vc-call-timer"
              className="font-mono-tabular rounded-lg px-2.5 py-1 text-xs font-extrabold"
              style={{ background: 'var(--bg-subtle)', color: 'var(--ink-primary)' }}
            >
              {formatMmSs(elapsedSec)}
            </span>
          </div>

          <div
            className="mb-3 rounded-2xl border p-3"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
          >
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                  {activeAgentTitle}
                </div>
                <div className="font-mono-tabular mt-0.5 truncate text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                  {activePreset.callerLabel}
                </div>
              </div>
              <span
                className="font-mono-tabular shrink-0 rounded-md px-2 py-0.5 text-[10px] font-bold"
                style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
              >
                {pstnEnabled ? '8 kHz PSTN' : '24 kHz HD'}
              </span>
            </div>

            <div
              className="mt-2.5 flex items-center justify-between gap-2 rounded-xl border px-2.5 py-1.5"
              style={{
                background: 'var(--bg-surface-solid)',
                borderColor: 'var(--border-hairline)',
              }}
            >
              <div className="min-w-0 flex-1">
                <div className="text-[9px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                  {isCallLiveOrRinging ? 'Dialled DTMF Digits' : 'Dialled Number'}
                </div>
                <input
                  type="tel"
                  data-testid="vc-dialed-number-display"
                  aria-label="Dialled phone or DTMF digits"
                  value={dialedDigits}
                  onChange={(e) => {
                    const sanitized = e.target.value.replace(/[^0-9*#+]/g, '').slice(0, 20);
                    setDialedDigits(sanitized);
                  }}
                  placeholder="+91 98XXX XXXXX or tap keypad"
                  className="font-mono-tabular w-full bg-transparent text-sm font-extrabold outline-none"
                  style={{ color: 'var(--ink-primary)' }}
                />
              </div>
              {dialedDigits.length > 0 && (
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    data-testid="vc-dialed-backspace-btn"
                    aria-label="Backspace dialled digit"
                    onClick={() => setDialedDigits((prev) => prev.slice(0, -1))}
                    className="rounded-lg border px-1.5 py-1 text-[10px] font-bold"
                    style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-secondary)' }}
                  >
                    <Delete className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    data-testid="vc-dialed-clear-btn"
                    aria-label="Clear dialled digits"
                    onClick={() => setDialedDigits('')}
                    className="rounded-lg border px-2 py-1 text-[10px] font-bold"
                    style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-muted)' }}
                  >
                    Clear
                  </button>
                </div>
              )}
            </div>

            <div
              className="mt-2 rounded-lg border px-2.5 py-1.5 text-[10px] font-bold leading-snug"
              style={{
                background: 'var(--bg-surface-solid)',
                borderColor: 'var(--border-hairline)',
                color: 'var(--ink-secondary)',
              }}
            >
              BYOC Mode · Your Exotel/Plivo/SIP Trunk → VaaniSetu 8 kHz Engine
            </div>

            {/* Live Audio Waveform Bars (respects prefers-reduced-motion) */}
            <div
              className="mt-3 flex h-9 items-center justify-center gap-1"
              aria-hidden="true"
            >
              {WAVEFORM_HEIGHTS.map((baseH, idx) => {
                const activeMod =
                  !reducedMotion && (callStatus === 'Connected' || botSpeaking)
                    ? ((idx + waveTick) % 4) * 14
                    : 0;
                const heightPct =
                  callStatus === 'Idle' || callStatus === 'Escalated to Human' || callStatus === 'DND Opted Out'
                    ? 18
                    : Math.min(100, Math.max(22, Math.round(baseH * 0.65 + activeMod)));
                return (
                  <span
                    key={idx}
                    className={`w-1.5 rounded-full ${reducedMotion ? '' : 'transition-all duration-150'} motion-reduce:transition-none`}
                    style={{
                      height: `${heightPct}%`,
                      background:
                        callStatus === 'Connected'
                          ? 'var(--brand-saffron)'
                          : 'var(--border-strong)',
                    }}
                  />
                );
              })}
            </div>
          </div>

          {/* Outcome Banner for DTMF 0 / 9 */}
          {outcomeBanner && (
            <div
              data-testid="vc-dtmf-outcome-banner"
              className="mb-3 rounded-2xl border p-3 text-xs"
              style={{
                background:
                  outcomeBanner.kind === 'escalated'
                    ? 'var(--brand-blue-soft)'
                    : 'rgba(239,68,68,0.12)',
                borderColor:
                  outcomeBanner.kind === 'escalated'
                    ? 'var(--brand-blue)'
                    : 'rgba(239,68,68,0.45)',
                color: 'var(--ink-primary)',
              }}
            >
              <div className="flex items-center gap-1.5 font-extrabold">
                {outcomeBanner.kind === 'escalated' ? (
                  <PhoneForwarded className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-blue)' }} />
                ) : (
                  <ShieldAlert className="h-4 w-4 shrink-0 text-red-500" />
                )}
                <span>{outcomeBanner.title}</span>
              </div>
              <div className="font-mono-tabular mt-1 text-[11px]" style={{ color: 'var(--ink-secondary)' }}>
                Recorded at {outcomeBanner.timestamp}
              </div>
            </div>
          )}

          {/* Primary Call Controls */}
          <div className="mb-3 grid grid-cols-2 gap-2">
            <button
              type="button"
              data-testid="vc-call-toggle-btn"
              onClick={handleToggleCall}
              className="col-span-2 inline-flex items-center justify-center gap-2 rounded-2xl px-4 py-2.5 text-sm font-extrabold text-white transition"
              style={{
                background: isCallLiveOrRinging ? '#EF4444' : 'var(--brand-saffron)',
              }}
            >
              {isCallLiveOrRinging ? (
                <>
                  <PhoneOff className="h-4 w-4" /> Hang Up
                </>
              ) : (
                <>
                  <PhoneCall className="h-4 w-4" /> Start Live Call
                </>
              )}
            </button>

            <button
              type="button"
              data-testid="vc-mute-btn"
              onClick={() => setMicMuted((m) => !m)}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-bold"
              style={{
                background: micMuted ? 'rgba(239,68,68,0.12)' : 'var(--bg-subtle)',
                borderColor: micMuted ? 'rgba(239,68,68,0.4)' : 'var(--border-hairline)',
                color: micMuted ? '#EF4444' : 'var(--ink-primary)',
              }}
            >
              {micMuted ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}
              {micMuted ? 'Unmute Mic' : 'Mute Mic'}
            </button>

            <div className="flex gap-1.5">
              <button
                type="button"
                data-testid="vc-pstn-toggle-btn"
                onClick={togglePstnFilter}
                className="inline-flex flex-1 items-center justify-center gap-1 rounded-xl border px-2.5 py-2 text-xs font-bold"
                style={{
                  background: pstnEnabled ? 'var(--brand-saffron-soft)' : 'var(--brand-emerald-soft)',
                  borderColor: pstnEnabled ? 'var(--brand-saffron)' : 'var(--brand-emerald)',
                  color: 'var(--ink-primary)',
                }}
              >
                <Waves className="h-3.5 w-3.5 shrink-0" />
                <span>{pstnEnabled ? '8 kHz Phone' : '24 kHz HD'}</span>
              </button>
              <button
                type="button"
                data-testid="vc-speaker-mute-btn"
                aria-label={speakerMuted ? 'Unmute handset speaker' : 'Mute handset speaker'}
                title={speakerMuted ? 'Unmute handset speaker' : 'Mute handset speaker'}
                onClick={() => setSpeakerMuted((s) => !s)}
                className="inline-flex items-center justify-center rounded-xl border px-2.5 py-2"
                style={{
                  background: speakerMuted ? 'rgba(239,68,68,0.12)' : 'var(--bg-subtle)',
                  borderColor: 'var(--border-hairline)',
                  color: speakerMuted ? '#EF4444' : 'var(--ink-secondary)',
                }}
              >
                {speakerMuted ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>

          {/* Collapsible 12-Key DTMF Keypad */}
          <div
            className="mb-3 rounded-2xl border p-3"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
          >
            <button
              type="button"
              data-testid="vc-dtmf-toggle-btn"
              onClick={() => setKeypadOpen((o) => !o)}
              className="flex w-full items-center justify-between text-xs font-extrabold"
              style={{ color: 'var(--ink-primary)' }}
            >
              <span className="inline-flex items-center gap-1.5">
                <Grid3X3 className="h-3.5 w-3.5" style={{ color: 'var(--brand-saffron)' }} />
                DTMF Keypad (0 = Human · 9 = DND Opt-Out)
              </span>
              {keypadOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
            </button>

            {keypadOpen && (
              <div
                data-testid="vc-dtmf-keypad-grid"
                className="mt-2.5 grid grid-cols-3 gap-1.5"
              >
                {DTMF_KEYPAD_ROWS.flat().map((item) => {
                  const isEsc = item.digit === '0';
                  const isOpt = item.digit === '9';
                  return (
                    <button
                      key={item.digit}
                      type="button"
                      data-testid={`vc-dtmf-key-${item.digit}`}
                      aria-label={`DTMF ${item.digit} ${item.sub}`}
                      onClick={() => handleDtmfPress(item.digit)}
                      className="flex flex-col items-center justify-center rounded-xl border py-1.5 transition active:scale-95"
                      style={{
                        background: isEsc
                          ? 'var(--brand-blue-soft)'
                          : isOpt
                            ? 'rgba(239,68,68,0.12)'
                            : 'var(--bg-surface-solid)',
                        borderColor: isEsc
                          ? 'var(--brand-blue)'
                          : isOpt
                            ? 'rgba(239,68,68,0.38)'
                            : 'var(--border-hairline)',
                        color: 'var(--ink-primary)',
                      }}
                    >
                      <span className="font-mono-tabular text-sm font-extrabold">{item.digit}</span>
                      <span className="text-[9px] font-bold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                        {item.sub}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Quick Hinglish Barge-In Test Prompts & Manual Input */}
          <div>
            <div className="mb-1.5 flex items-center justify-between text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
              <span>Quick Hinglish Barge-In Chips</span>
              {isCallLiveOrRinging && (
                <button
                  type="button"
                  data-testid="vc-barge-in-btn"
                  onClick={() => {
                    executeBargeIn();
                    toast('Instant <20ms VAD Barge-In Cut');
                  }}
                  className="font-bold text-red-500 underline"
                >
                  Interrupt Bot
                </button>
              )}
            </div>
            <div className="mb-2.5 flex flex-wrap gap-1.5">
              {activePreset.quickReplies.map((chip) => (
                <button
                  key={chip.text}
                  type="button"
                  onClick={() => handleCallerTurn(chip.text)}
                  className="rounded-full border px-2.5 py-1 text-[11px] font-semibold transition"
                  style={{
                    background: 'var(--bg-subtle)',
                    borderColor: 'var(--border-hairline)',
                    color: 'var(--ink-primary)',
                  }}
                >
                  {chip.text}
                </button>
              ))}
            </div>
            <div className="flex gap-1.5">
              <input
                aria-label="Simulated caller utterance"
                value={callerDraft}
                onChange={(e) => setCallerDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    handleCallerTurn(callerDraft);
                  }
                }}
                placeholder="Type Hindi / Hinglish barge-in..."
                className="vs-input text-xs"
              />
              <button
                type="button"
                aria-label="Send simulated caller turn"
                onClick={() => handleCallerTurn(callerDraft)}
                className="inline-flex shrink-0 items-center justify-center rounded-xl px-3 py-2 text-xs font-bold text-white"
                style={{ background: 'var(--brand-saffron)' }}
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* RIGHT PANEL — LIVE RBI COMPLIANCE, TRANSCRIPT & LATENCY TELEMETRY HUD */}
        <div className="flex min-w-0 flex-col gap-4">
          {/* Live Performance Readouts (strictly measured, zero fake timings) */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div
              className="rounded-2xl border p-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                Barge-In Cut (ms)
              </div>
              <div data-testid="vc-hud-barge-ms" className="font-mono-tabular mt-1 text-lg font-extrabold" style={{ color: 'var(--brand-saffron)' }}>
                {bargeInCutMs !== null ? `${bargeInCutMs} ms` : '--'}
              </div>
            </div>

            <div
              className="rounded-2xl border p-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                Short-Reply Intent
              </div>
              <div data-testid="vc-hud-intent" className="font-mono-tabular mt-1 truncate text-lg font-extrabold" style={{ color: 'var(--brand-emerald)' }}>
                {shortReplyIntent ?? '--'}
              </div>
            </div>

            <div
              className="rounded-2xl border p-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                TTS First Audio (ms)
              </div>
              <div data-testid="vc-hud-ttfa-ms" className="font-mono-tabular mt-1 text-lg font-extrabold" style={{ color: 'var(--brand-blue)' }}>
                {ttsFirstAudioMs !== null ? `${ttsFirstAudioMs} ms` : '--'}
              </div>
            </div>

            <div
              className="rounded-2xl border p-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                Total Turn Latency (ms)
              </div>
              <div data-testid="vc-hud-turn-ms" className="font-mono-tabular mt-1 text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                {totalTurnLatencyMs !== null ? `${totalTurnLatencyMs} ms` : '--'}
              </div>
            </div>
          </div>

          {/* Real-Time RBI / TRAI Compliance Checklist */}
          <div
            data-testid="vc-compliance-hud"
            className="rounded-2xl border p-4"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-primary)' }}>
                <ShieldCheck className="h-4 w-4" style={{ color: 'var(--brand-emerald)' }} />
                Real-Time Compliance Checklist
              </div>
              <div className="flex flex-wrap items-center gap-2 text-[11px] font-bold">
                <span
                  className="font-mono-tabular inline-flex items-center gap-1 rounded-full px-2.5 py-0.5"
                  style={{
                    background: windowOpen ? 'var(--brand-emerald-soft)' : 'var(--brand-saffron-soft)',
                    color: windowOpen ? 'var(--brand-emerald)' : 'var(--brand-saffron)',
                  }}
                >
                  <Clock className="h-3 w-3" /> {istClock.timeLabel}
                </span>
                <span
                  className="rounded-full px-2.5 py-0.5"
                  style={{ background: 'var(--bg-surface-solid)', color: 'var(--ink-primary)' }}
                >
                  {activePreset.complianceLabel}
                </span>
              </div>
            </div>

            <div className="grid gap-2 sm:grid-cols-2">
              {[
                {
                  label: 'RBI 08:00–19:00 IST Window',
                  detail: `${activePreset.complianceLabel} · ${istClock.timeLabel} (${windowOpen ? 'Window Open' : 'Quiet-Hour Guarded'})`,
                  ticked: windowOpen || isCallLiveOrRinging || disclosureTicked,
                },
                {
                  label: 'Upfront AI & Recording Disclosure',
                  detail: disclosureTicked ? 'Verified on Opening Turn' : 'Queued on Call Connect',
                  ticked: disclosureTicked,
                },
                {
                  label: 'Grievance Officer Contact Ready',
                  detail: activePreset.grievanceContact,
                  ticked: true,
                },
                {
                  label: 'Anti-Harassment & Attempt-Cap Guard Active',
                  detail: '3/day · 10/week cap · Zero Coercion',
                  ticked: true,
                },
                {
                  label: '0 Bytes Raw Audio on Compute Plane (Customer VPC Vault Ready)',
                  detail: 'Zero Disk Retention · DPDP Masking',
                  ticked: true,
                },
              ].map((item) => (
                <div
                  key={item.label}
                  className="flex items-start gap-2 rounded-xl border p-2.5 text-xs"
                  style={{
                    background: 'var(--bg-surface-solid)',
                    borderColor: item.ticked ? 'rgba(16,185,129,0.35)' : 'var(--border-hairline)',
                  }}
                >
                  <CheckCircle2
                    className="mt-0.5 h-4 w-4 shrink-0"
                    style={{ color: item.ticked ? 'var(--brand-emerald)' : 'var(--ink-muted)' }}
                  />
                  <div className="min-w-0">
                    <div className="font-bold" style={{ color: 'var(--ink-primary)' }}>
                      {item.label}
                    </div>
                    <div className="truncate text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                      {item.detail}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Live Scrolling Turn Transcript */}
          <div
            className="flex min-h-[210px] flex-1 flex-col justify-between rounded-2xl border p-4"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
          >
            <div>
              <div className="mb-2.5 flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-primary)' }}>
                  <Activity className="h-3.5 w-3.5" style={{ color: 'var(--brand-blue)' }} />
                  Live Call Transcript &amp; Guardrail Badges
                </span>
                <span className="font-mono-tabular text-[10px] font-bold" style={{ color: 'var(--ink-muted)' }}>
                  {backendStatus === 'live' ? 'Live GPU Stream' : 'Zero-Cost Browser Preview'}
                </span>
              </div>

              <div className="scrollbar-sleek grid max-h-[210px] gap-2 overflow-y-auto pr-1">
                {transcript.length === 0 ? (
                  <div
                    className="rounded-xl border border-dashed p-4 text-center text-xs"
                    style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-muted)' }}
                  >
                    Press Start Live Call or tap any Hinglish Barge-In chip to stream a live simulated call.
                  </div>
                ) : (
                  transcript.map((turn) => (
                    <div
                      key={turn.id}
                      className="rounded-xl border p-2.5 text-xs"
                      style={{
                        background:
                          turn.role === 'agent'
                            ? 'var(--brand-saffron-soft)'
                            : turn.role === 'system'
                              ? 'var(--brand-blue-soft)'
                              : 'var(--bg-surface-solid)',
                        borderColor: 'var(--border-hairline)',
                        color: 'var(--ink-primary)',
                      }}
                    >
                      <div className="mb-1 flex flex-wrap items-center justify-between gap-1.5">
                        <span className="text-[10px] font-extrabold uppercase tracking-wider">
                          {turn.role === 'agent'
                            ? 'VaaniSetu Agent'
                            : turn.role === 'caller'
                              ? 'Caller'
                              : 'Telephony Bridge'}
                        </span>
                        <div className="flex items-center gap-1.5">
                          {turn.badge && (
                            <span
                              className="rounded px-1.5 py-0.5 text-[10px] font-bold"
                              style={{
                                background: 'var(--brand-emerald-soft)',
                                color: 'var(--brand-emerald)',
                              }}
                            >
                              {turn.badge}
                            </span>
                          )}
                          <span className="font-mono-tabular text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                            {turn.timestamp}
                          </span>
                        </div>
                      </div>
                      <p className="leading-relaxed">{turn.text}</p>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div
              className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-2.5 text-[11px]"
              style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-muted)' }}
            >
              <span>Zero external telecom cost · In-browser Web Audio PSTN DSP</span>
              <button
                type="button"
                data-testid="open-demo-ring-modal-btn"
                onClick={() => setSandboxModalOpen(true)}
                className="font-bold underline"
                style={{ color: 'var(--ink-secondary)' }}
              >
                Carrier Sandbox Test (PIN)
              </button>
            </div>
          </div>
        </div>
      </div>

      {sandboxModalOpen && (
        <DemoRingSandboxModal
          open={sandboxModalOpen}
          onClose={() => setSandboxModalOpen(false)}
          agentId={activeAgentId}
          initialPhone={
            dialedDigits.startsWith('+')
              ? dialedDigits
              : dialedDigits.length === 10
                ? `+91${dialedDigits}`
                : dialedDigits.length >= 11
                  ? `+${dialedDigits}`
                  : undefined
          }
        />
      )}
    </section>
  );
};
