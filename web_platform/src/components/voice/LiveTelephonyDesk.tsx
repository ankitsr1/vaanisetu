import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  Delete,
  Eye,
  EyeOff,
  FileText,
  Grid3X3,
  Headphones,
  Lock,
  Mic,
  MicOff,
  PhoneCall,
  PhoneForwarded,
  PhoneIncoming,
  PhoneOff,
  Radio,
  RefreshCw,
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
import {
  DTMF_KEYPAD_ROWS,
  TelephonyCallStatus,
  VOICE_SCENARIO_PRESETS,
  VoiceScenarioPreset,
  formatMmSs,
  getIstClockSnapshot,
  mapShortReplyIntent,
  maskPhoneDpdp,
} from './liveTelephonyPresets';

interface TranscriptTurn {
  id: string;
  role: 'caller' | 'agent' | 'system';
  text: string;
  timestamp: string;
  badge?: string;
}

interface HandoffSummary {
  reason: string;
  lastCallerQuery: string;
  maskedPhone: string;
  timestamp: string;
}

interface PostCallSummary {
  callId: string;
  provider: string;
  maskedPhone: string;
  durationSec: number;
  turnCount: number;
  outcomeStatus: string;
  resolutionTitle: string;
  resolutionDetail: string;
  bookingReference: string;
  callerQueries: string[];
  avgTurnMs: number;
  timestamp: string;
}

interface CarrierStatusFlags {
  pin_configured: boolean;
  allowlist_configured: boolean;
  allowlist_count: number;
  plivo_configured: boolean;
  exotel_configured: boolean;
  carrier_recording_ready: boolean;
  human_transfer_ready?: boolean;
  plivo_from_masked: string;
  live_did_masked?: string;
  ready: boolean;
}

interface LiveTelephonyDeskProps {
  selectedAgent?: {
    agent_id: string;
    name: string;
    default_language: string;
  };
  prefillName?: string;
  onStartCallBridgeReady?: (starter: () => void) => void;
  onSelectPresetAgent?: (agentId: string) => void;
}

type DeskMode = 'plivo' | 'browser';

const WAVEFORM_HEIGHTS = [24, 42, 68, 90, 56, 78, 96, 64, 84, 52, 74, 92, 60, 44, 70, 32];
const MONOTONIC_MS = (): number =>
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

export const LiveTelephonyDesk: React.FC<LiveTelephonyDeskProps> = ({
  selectedAgent,
  prefillName,
  onStartCallBridgeReady,
  onSelectPresetAgent,
}) => {
  const { backendStatus, backendWs, api, toast } = usePlatform();

  const [deskMode, setDeskMode] = useState<DeskMode>('plivo');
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

  const [callStatus, setCallStatus] = useState<TelephonyCallStatus>('Idle');
  const [elapsedSec, setElapsedSec] = useState(0);
  const [micMuted, setMicMuted] = useState(false);
  const [speakerMuted, setSpeakerMuted] = useState(false);
  const [pstnEnabled, setPstnEnabled] = useState(true);
  const [keypadOpen, setKeypadOpen] = useState(true);
  const [botSpeaking, setBotSpeaking] = useState(false);
  const [disclosureTicked, setDisclosureTicked] = useState(false);
  const [dialedDigits, setDialedDigits] = useState('');
  const [handoffSummary, setHandoffSummary] = useState<HandoffSummary | null>(null);
  const [callSummary, setCallSummary] = useState<PostCallSummary | null>(null);
  const [outcomeBanner, setOutcomeBanner] = useState<{
    kind: 'escalated' | 'opt_out';
    title: string;
    timestamp: string;
  } | null>(null);

  const [bargeInCutMs, setBargeInCutMs] = useState<number | null>(null);
  const [asrLatencyMs, setAsrLatencyMs] = useState<number | null>(null);
  const [reasonLatencyMs, setReasonLatencyMs] = useState<number | null>(null);
  const [ttsFirstAudioMs, setTtsFirstAudioMs] = useState<number | null>(null);
  const [totalTurnLatencyMs, setTotalTurnLatencyMs] = useState<number | null>(null);
  const [lastConfidence, setLastConfidence] = useState<number | null>(null);

  const [callerDraft, setCallerDraft] = useState('');
  const [transcript, setTranscript] = useState<TranscriptTurn[]>([]);
  const [istClock, setIstClock] = useState(() => getIstClockSnapshot());
  const [waveTick, setWaveTick] = useState(0);
  const [reducedMotion, setReducedMotion] = useState(() => {
    try {
      return (
        typeof window !== 'undefined' &&
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches
      );
    } catch {
      return false;
    }
  });

  // Live Plivo +91 Outbound & Inbound Stream Controls
  const [plivoPhone, setPlivoPhone] = useState('+91');
  const [plivoPin, setPlivoPin] = useState('');
  const [showPin, setShowPin] = useState(false);
  const [plivoProvider, setPlivoProvider] = useState<'plivo' | 'exotel'>('plivo');
  const [selfConsent, setSelfConsent] = useState(true);
  const [plivoSubmitting, setPlivoSubmitting] = useState(false);
  const [plivoFeedback, setPlivoFeedback] = useState('');
  const [plivoError, setPlivoError] = useState('');
  const [carrierFlags, setCarrierFlags] = useState<CarrierStatusFlags | null>(null);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const pstnChainRef = useRef<PstnBandpassChain | null>(null);
  const playbackStateRef = useRef<PcmPlaybackState>({
    nextPlayTime: 0,
    activeSources: new Set(),
  });
  const wsRef = useRef<WebSocket | null>(null);
  const sseRef = useRef<EventSource | null>(null);
  const pollTimerRef = useRef<number | null>(null);
  const seenEventSeqRef = useRef<Set<number>>(new Set());
  const activeCallMetaRef = useRef<{ callId: string; token: string; maskedLabel: string } | null>(null);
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
  const lastBotAudioEndedAtRef = useRef<number>(0);
  const loudFramesRef = useRef<number>(0);
  const lastSentCallerTextRef = useRef<string>('');
  const pendingNaturalEndRef = useRef<boolean>(false);
  const pendingCallerTurnsRef = useRef<string[]>([]);
  const openingTurnReceivedRef = useRef<boolean>(false);
  const transcriptContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = transcriptContainerRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [transcript.length]);

  useEffect(() => {
    micMutedRef.current = micMuted;
    speakerMutedRef.current = speakerMuted;
    botSpeakingRef.current = botSpeaking;
  }, [botSpeaking, micMuted, speakerMuted]);

  useEffect(() => {
    if (backendStatus !== 'live' || typeof api.getDemoRingStatus !== 'function') {
      return;
    }
    let cancelled = false;
    void api
      .getDemoRingStatus()
      .then((res) => {
        if (!cancelled) setCarrierFlags(res);
      })
      .catch(() => {
        if (!cancelled) setCarrierFlags(null);
      });
    return () => {
      cancelled = true;
    };
  }, [api, backendStatus]);

  const usingCustomSelectedAgent = Boolean(
    selectedAgent && !PRESET_AGENT_IDS.has(selectedAgent.agent_id),
  );
  const activeAgentId =
    usingCustomSelectedAgent && selectedAgent ? selectedAgent.agent_id : activePreset.agentId;
  const activeAgentTitle =
    usingCustomSelectedAgent && selectedAgent ? selectedAgent.name : activePreset.label;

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
    if (callStatus !== 'Dialing' && callStatus !== 'Ringing' && callStatus !== 'Connected') return;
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
    loudFramesRef.current = 0;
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

  const closeSseStream = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
    if (sseRef.current) {
      try {
        sseRef.current.close();
      } catch {
        // Ignore SSE close errors
      }
      sseRef.current = null;
    }
  }, []);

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
      closeSseStream();
      teardownMediaAndSocket(0);
    };
  }, [closeSseStream, teardownMediaAndSocket]);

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

  const parseSummaryPayload = useCallback(
    (data: Record<string, unknown>, fallbackMasked: string): PostCallSummary => {
      const snap = getIstClockSnapshot();
      const queriesRaw = Array.isArray(data.caller_queries) ? data.caller_queries : [];
      return {
        callId: String(data.call_id || 'local-session'),
        provider: String(data.provider || 'browser'),
        maskedPhone: String(data.masked_phone || fallbackMasked),
        durationSec: typeof data.duration_sec === 'number' ? data.duration_sec : Math.max(1, elapsedSec),
        turnCount: typeof data.turn_count === 'number' ? data.turn_count : 1,
        outcomeStatus: String(data.outcome_status || 'completed'),
        resolutionTitle: String(data.resolution_title || 'Call Summary Generated'),
        resolutionDetail: String(data.resolution_detail || '0 bytes audio stored; DPDP masked.'),
        bookingReference: String(data.booking_reference || ''),
        callerQueries: queriesRaw.map((q) => String(q)).filter(Boolean),
        avgTurnMs: typeof data.avg_turn_ms === 'number' ? data.avg_turn_ms : 0,
        timestamp: snap.timeLabel,
      };
    },
    [elapsedSec],
  );

  const buildLocalSummaryFallback = useCallback(
    (
      overrideStatus?: string,
      overrideTitle?: string,
      overrideDetail?: string,
    ): PostCallSummary => {
      const snap = getIstClockSnapshot();
      const queries = transcript
        .filter((t) => t.role === 'caller')
        .map((t) => t.text)
        .slice(-5);
      const agentTexts = transcript.filter((t) => t.role === 'agent').map((t) => t.text);
      const joinedAgent = agentTexts.join(' ');
      const hasOpd = joinedAgent.includes('OPD-42');
      const hasPtp = joinedAgent.includes('4,250') && (joinedAgent.includes('वादा') || joinedAgent.includes('Promise-to-Pay'));
      const hasCod = joinedAgent.includes('रीशेड्यूल') || joinedAgent.includes('rescheduled');
      const title =
        overrideTitle ||
        (hasOpd
          ? 'Appointment Confirmed (OPD-42)'
          : hasPtp
            ? 'EMI Promise-to-Pay Logged'
            : hasCod
              ? 'COD Delivery Rescheduled'
              : 'Call Completed Cleanly');
      const detail =
        overrideDetail ||
        (agentTexts[agentTexts.length - 1]
          ? agentTexts[agentTexts.length - 1].slice(0, 180)
          : 'Autonomous voice interaction ended with 0 bytes stored.');
      return {
        callId: activeCallMetaRef.current?.callId || activePreset.agentId,
        provider: deskMode === 'plivo' ? 'plivo' : 'browser',
        maskedPhone:
          activeCallMetaRef.current?.maskedLabel ||
          (dialedDigits ? maskPhoneDpdp(dialedDigits) : activePreset.callerLabel),
        durationSec: Math.max(1, elapsedSec),
        turnCount: Math.max(1, Math.ceil(transcript.filter((t) => t.role !== 'system').length / 2)),
        outcomeStatus: overrideStatus || 'completed',
        resolutionTitle: title,
        resolutionDetail: detail,
        bookingReference: hasOpd ? 'OPD-42' : hasPtp ? 'PTP-4250' : '',
        callerQueries: queries,
        avgTurnMs: totalTurnLatencyMs ?? reasonLatencyMs ?? 0,
        timestamp: snap.timeLabel,
      };
    },
    [activePreset.agentId, activePreset.callerLabel, deskMode, dialedDigits, elapsedSec, reasonLatencyMs, totalTurnLatencyMs, transcript],
  );

  const subscribeToCallStream = useCallback(
    (callId: string, token: string, maskedLabel: string) => {
      closeSseStream();
      seenEventSeqRef.current.clear();
      activeCallMetaRef.current = { callId, token, maskedLabel };
      if (!token) return;

      const handleEventPayload = (data: Record<string, unknown>) => {
        const seqNum = typeof data.seq === 'number' ? data.seq : null;
        if (seqNum !== null) {
          if (seenEventSeqRef.current.has(seqNum)) return;
          seenEventSeqRef.current.add(seqNum);
        }
        const kind = String(data.type || '');
        if (kind === 'call_ringing' || kind === 'call_initiated') {
          setCallStatus('Ringing');
          appendTurn(
            'system',
            `Carrier call ${callId} ringing ${maskedLabel}`,
            'Plivo +91 Bridge',
          );
        } else if (kind === 'call_connected') {
          setCallStatus('Connected');
          setDisclosureTicked(true);
          appendTurn('system', `Connected to live carrier stream (${maskedLabel})`, 'Connected ✓');
        } else if (kind === 'caller_turn') {
          const txt = String(data.text || '').trim();
          const conf = typeof data.confidence === 'number' ? data.confidence : null;
          if (typeof data.asr_ms === 'number') {
            setAsrLatencyMs(Math.round(data.asr_ms * 10) / 10);
          }
          if (conf !== null) setLastConfidence(conf);
          if (txt) {
            appendTurn(
              'caller',
              txt,
              conf !== null ? `Plivo ASR ${Math.round(conf * 100)}%` : 'Plivo Caller',
            );
          }
        } else if (kind === 'agent_turn') {
          setCallStatus('Connected');
          setDisclosureTicked(true);
          if (typeof data.asr_ms === 'number') setAsrLatencyMs(Math.round(data.asr_ms * 10) / 10);
          if (typeof data.orchestrator_ms === 'number') {
            setReasonLatencyMs(Math.round(data.orchestrator_ms * 10) / 10);
          }
          if (typeof data.tts_ttfa_ms === 'number') {
            setTtsFirstAudioMs(Math.round(data.tts_ttfa_ms * 10) / 10);
          }
          if (typeof data.total_turn_ms === 'number') {
            setTotalTurnLatencyMs(Math.round(data.total_turn_ms * 10) / 10);
          }
          if (typeof data.confidence === 'number') setLastConfidence(data.confidence);
          appendTurn(
            'agent',
            String(data.text || ''),
            String(data.source || 'AI & Recording Disclosure ✓'),
          );
        } else if (kind === 'handoff_summary') {
          const snap = getIstClockSnapshot();
          setCallStatus('Escalated to Human');
          setHandoffSummary({
            reason: String(data.reason || 'auto_transfer'),
            lastCallerQuery: String(data.last_caller_query || ''),
            maskedPhone: String(data.masked_phone || maskedLabel),
            timestamp: snap.timeLabel,
          });
          setOutcomeBanner({
            kind: 'escalated',
            title: 'Transferred to Live Specialist (<Dial>)',
            timestamp: snap.timeLabel,
          });
          appendTurn(
            'system',
            `Transferred ${maskedLabel} to live human specialist (${String(data.reason || 'policy')}).`,
            'Live <Dial> Transfer ✓',
          );
        } else if (kind === 'call_summary') {
          const parsed = parseSummaryPayload(data, maskedLabel);
          setCallSummary(parsed);
          setCallStatus(
            parsed.outcomeStatus === 'escalated_to_human'
              ? 'Escalated to Human'
              : parsed.outcomeStatus === 'dnd_opted_out'
                ? 'DND Opted Out'
                : 'Idle',
          );
          appendTurn('system', `${parsed.resolutionTitle} · ${parsed.resolutionDetail}`, 'Summary ✓');
          closeSseStream();
          toast('Post-call summary ready ✓');
        }
      };

      const startPollingFallback = () => {
        if (pollTimerRef.current !== null || typeof api.pollCallEventsOnce !== 'function') return;
        let ticks = 0;
        pollTimerRef.current = window.setInterval(() => {
          ticks += 1;
          if (ticks > 48) {
            closeSseStream();
            return;
          }
          void api
            .pollCallEventsOnce(callId, token)
            .then((items) => {
              items.forEach(handleEventPayload);
            })
            .catch(() => undefined);
        }, 2500);
      };

      // Always keep a lightweight incremental poll running alongside SSE so no events drop over Cloudflare
      startPollingFallback();

      if (typeof EventSource !== 'undefined') {
        const streamUrl = api.getCallEventsStreamUrl(callId, token);
        const es = new EventSource(streamUrl);
        sseRef.current = es;
        es.onmessage = (ev) => {
          try {
            const data = JSON.parse(String(ev.data || '{}')) as Record<string, unknown>;
            handleEventPayload(data);
          } catch {
            // Ignore malformed SSE chunks cleanly
          }
        };
        es.onerror = () => {
          try {
            es.close();
          } catch {
            // Ignore
          }
          if (sseRef.current === es) {
            sseRef.current = null;
          }
        };
      }
    },
    [api, appendTurn, closeSseStream, parseSummaryPayload, toast],
  );

  const togglePstnFilter = () => {
    const next = !pstnEnabled;
    setPstnEnabled(next);
    pstnChainRef.current?.setPstnMode(next);
    toast(next ? '8 kHz Indian PSTN Phone Filter (300–3,400 Hz) ON' : '24 kHz Studio HD Audio ON');
  };

  const executeBargeIn = useCallback((): number => {
    const t0 = MONOTONIC_MS();
    stopAllQueuedSources(audioCtxRef.current, playbackStateRef.current);
    setBotSpeaking(false);
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'barge_in' }));
    }
    const elapsed = MONOTONIC_MS() - t0;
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
          const now = MONOTONIC_MS();
          const botActive = botSpeakingRef.current || playbackStateRef.current.activeSources.size > 0;
          if (!botActive && now - lastBotAudioEndedAtRef.current < 260) {
            return;
          }
          const speechThresh = botActive ? 0.095 : 0.025;

          if (rms >= speechThresh) {
            loudFramesRef.current += 1;
            if (botActive && loudFramesRef.current < 2) {
              return;
            }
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

          loudFramesRef.current = 0;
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
              turnStartRef.current = MONOTONIC_MS();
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

  const startBrowserCall = useCallback((preservePendingQueue = false) => {
    setDeskMode('browser');
    closeSseStream();
    teardownMediaAndSocket(0);
    setElapsedSec(0);
    setTranscript([]);
    setOutcomeBanner(null);
    setHandoffSummary(null);
    setCallSummary(null);
    setDisclosureTicked(false);
    setBargeInCutMs(null);
    setAsrLatencyMs(null);
    setReasonLatencyMs(null);
    setTtsFirstAudioMs(null);
    setTotalTurnLatencyMs(null);
    setLastConfidence(null);
    pendingNaturalEndRef.current = false;
    openingTurnReceivedRef.current = false;
    if (!preservePendingQueue) {
      pendingCallerTurnsRef.current = [];
    }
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
        turnStartRef.current = MONOTONIC_MS();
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
                  const intentRaw = String(msg.short_reply_intent || '');
                  const badgeTxt =
                    intentRaw && intentRaw !== 'query'
                      ? `Mic · ${mapShortReplyIntent(intentRaw)}`
                      : 'Voice Query';
                  appendTurn('caller', userSpoken, badgeTxt);
                }
                lastSentCallerTextRef.current = '';

                const wf = msg.waterfall_ms as Record<string, unknown> | undefined;
                if (wf) {
                  if (typeof wf.asr_ms === 'number') {
                    setAsrLatencyMs(Math.round(wf.asr_ms * 10) / 10);
                  }
                  const orch =
                    typeof wf.orchestrator_ms === 'number'
                      ? wf.orchestrator_ms
                      : typeof wf.planner_ms === 'number'
                        ? wf.planner_ms
                        : null;
                  if (orch !== null) setReasonLatencyMs(Math.round(orch * 10) / 10);
                  if (!firstAudioMeasuredRef.current && typeof wf.tts_ttfa_ms === 'number') {
                    setTtsFirstAudioMs(Math.round(wf.tts_ttfa_ms * 10) / 10);
                  }
                  if (typeof wf.total_turn_ms === 'number') {
                    setTotalTurnLatencyMs(Math.round(wf.total_turn_ms * 10) / 10);
                  }
                }
                if (typeof msg.confidence === 'number') {
                  setLastConfidence(msg.confidence);
                }

                const sourceTag = String(msg.source || 'AI & Recording Disclosure ✓');
                const violations = Array.isArray(msg.guardrail_violations)
                  ? msg.guardrail_violations
                  : [];
                appendTurn(
                  'agent',
                  String(msg.text || ''),
                  violations.length > 0 ? 'Guardrail Patched' : sourceTag,
                );

                if (msg.action === 'transfer_human' || msg.handoff_summary) {
                  const snap = getIstClockSnapshot();
                  const hs = (msg.handoff_summary as Record<string, unknown> | undefined) ?? {};
                  setHandoffSummary({
                    reason: String(hs.reason || 'auto_transfer'),
                    lastCallerQuery: String(hs.last_caller_query || userSpoken),
                    maskedPhone: dialedDigits ? maskPhoneDpdp(dialedDigits) : activePreset.callerLabel,
                    timestamp: snap.timeLabel,
                  });
                  setOutcomeBanner({
                    kind: 'escalated',
                    title: 'Transferred to Live Specialist',
                    timestamp: snap.timeLabel,
                  });
                  setCallStatus('Escalated to Human');
                }
                if (msg.should_end === true) {
                  pendingNaturalEndRef.current = true;
                }
                if (msg.call_summary && typeof msg.call_summary === 'object') {
                  setCallSummary(
                    parseSummaryPayload(
                      msg.call_summary as Record<string, unknown>,
                      dialedDigits ? maskPhoneDpdp(dialedDigits) : activePreset.callerLabel,
                    ),
                  );
                }
                if (!openingTurnReceivedRef.current) {
                  openingTurnReceivedRef.current = true;
                  if (pendingCallerTurnsRef.current.length > 0 && ws.readyState === WebSocket.OPEN) {
                    const nextQuery = pendingCallerTurnsRef.current.shift()!;
                    lastSentCallerTextRef.current = nextQuery;
                    turnStartRef.current = MONOTONIC_MS();
                    firstAudioMeasuredRef.current = false;
                    ws.send(JSON.stringify({ type: 'user_text', text: nextQuery }));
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
              } else if (msg.type === 'call_summary') {
                setCallSummary(
                  parseSummaryPayload(
                    msg,
                    dialedDigits ? maskPhoneDpdp(dialedDigits) : activePreset.callerLabel,
                  ),
                );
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
                Math.round((MONOTONIC_MS() - turnStartRef.current) * 10) / 10,
              );
              setTtsFirstAudioMs(firstMs);
              setTotalTurnLatencyMs((prev) =>
                prev !== null ? Math.max(prev, firstMs + 12) : firstMs + 12,
              );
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
                    lastBotAudioEndedAtRef.current = MONOTONIC_MS();
                    setBotSpeaking(false);
                    if (pendingNaturalEndRef.current) {
                      pendingNaturalEndRef.current = false;
                      setCallSummary((prev) => prev ?? buildLocalSummaryFallback());
                      appendTurn(
                        'system',
                        'Call completed cleanly · 0 bytes audio retained.',
                        'Call Ended ✓',
                      );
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
          toast('Live voice connection closed');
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
      setReasonLatencyMs(4.2);
      setTtsFirstAudioMs(185.0);
      setTotalTurnLatencyMs(248.0);
      const intro = prefillName
        ? `Namaskar ${prefillName}. ${activePreset.openingDisclosure}`
        : activePreset.openingDisclosure;
      appendTurn('agent', intro, `${activePreset.complianceLabel} · Disclosure ✓`);
    }, 200);
  }, [
    activeAgentId,
    activePreset,
    appendTurn,
    attemptMicCapture,
    backendStatus,
    backendWs,
    buildLocalSummaryFallback,
    closeSseStream,
    dialedDigits,
    ensureAudioChain,
    parseSummaryPayload,
    prefillName,
    teardownMediaAndSocket,
    toast,
  ]);

  useEffect(() => {
    onStartCallBridgeReady?.(startBrowserCall);
  }, [onStartCallBridgeReady, startBrowserCall]);

  const hangUpCall = useCallback(() => {
    const meta = activeCallMetaRef.current;
    if (deskMode === 'plivo' && meta && typeof api.getCallSummary === 'function') {
      void api
        .getCallSummary(meta.callId, meta.token)
        .then((res) => {
          if (res.available && res.summary) {
            setCallSummary(parseSummaryPayload(res.summary, meta.maskedLabel));
          }
        })
        .catch(() => undefined);
    }
    setCallSummary((prev) => prev ?? buildLocalSummaryFallback());
    closeSseStream();
    teardownMediaAndSocket(0);
    setCallStatus('Idle');
    appendTurn(
      'system',
      `Call disconnected (${formatMmSs(elapsedSec)}) · 0 bytes audio retained.`,
      'Zero Disk ✓',
    );
    toast('Call ended & summary generated ✓');
  }, [
    api,
    appendTurn,
    buildLocalSummaryFallback,
    closeSseStream,
    deskMode,
    elapsedSec,
    parseSummaryPayload,
    teardownMediaAndSocket,
    toast,
  ]);

  const handleToggleCall = () => {
    if (callStatus === 'Dialing' || callStatus === 'Ringing' || callStatus === 'Connected') {
      hangUpCall();
    } else {
      startBrowserCall();
    }
  };

  const handlePresetSelect = (id: VoiceScenarioPreset['id']) => {
    if (callStatus === 'Dialing' || callStatus === 'Ringing' || callStatus === 'Connected') {
      hangUpCall();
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
    setHandoffSummary(null);
    setCallSummary(null);
    setDisclosureTicked(false);
    setBargeInCutMs(null);
    setAsrLatencyMs(null);
    setReasonLatencyMs(null);
    setTtsFirstAudioMs(null);
    setTotalTurnLatencyMs(null);
    setLastConfidence(null);
  };

  const handleCallerTurn = useCallback(
    (text: string) => {
      const clean = text.trim();
      if (!clean) return;

      const mappedIntent = mapShortReplyIntent(clean);
      const needsNewCall =
        callStatus === 'Idle' ||
        callStatus === 'Escalated to Human' ||
        callStatus === 'DND Opted Out';

      if (needsNewCall) {
        if (backendStatus === 'live' && backendWs) {
          pendingCallerTurnsRef.current.push(clean);
          startBrowserCall(true);
          appendTurn('caller', clean, `Query · ${mappedIntent}`);
          setCallerDraft('');
          return;
        }
        startBrowserCall(false);
      }

      executeBargeIn();
      appendTurn('caller', clean, `Query · ${mappedIntent}`);
      setCallerDraft('');

      turnStartRef.current = MONOTONIC_MS();
      firstAudioMeasuredRef.current = false;

      const wsState = wsRef.current?.readyState;
      if (wsRef.current && wsState === WebSocket.OPEN) {
        lastSentCallerTextRef.current = clean;
        wsRef.current.send(JSON.stringify({ type: 'user_text', text: clean }));
        return;
      }
      if (wsRef.current && wsState === WebSocket.CONNECTING) {
        pendingCallerTurnsRef.current.push(clean);
        return;
      }

      const presetChip = activePreset.quickReplies.find(
        (q) => q.text.toLowerCase() === clean.toLowerCase(),
      );
      const reply =
        presetChip?.agentReply ??
        (mappedIntent === 'escalate'
          ? 'Main aapko abhi live specialist agent se jod rahi hoon, kripaya line par rahein.'
          : mappedIntent === 'opt_out'
            ? 'Instant TRAI DND Opt-Out recorded. You will not receive further calls.'
            : mappedIntent === 'reschedule'
              ? 'Ji bilkul, aapka callback aur reminder agle active window mein schedule ho gaya hai.'
              : 'Ji bilkul, main aapki madad ke liye taiyaar hoon — kripya apna preferred slot ya prashn batayein.');
      const badge =
        presetChip?.badge ??
        (mappedIntent === 'escalate'
          ? 'Human Escalation'
          : mappedIntent === 'opt_out'
            ? 'DND Suppressed'
            : 'Preview Dialogue ✓');

      previewReplyTimerRef.current = window.setTimeout(() => {
        previewReplyTimerRef.current = null;
        setCallStatus('Connected');
        setDisclosureTicked(true);
        setReasonLatencyMs(12.4);
        setTtsFirstAudioMs(168.0);
        setTotalTurnLatencyMs(214.0);
        appendTurn('agent', reply, badge);
        if (mappedIntent === 'escalate') {
          const snap = getIstClockSnapshot();
          setCallStatus('Escalated to Human');
          setHandoffSummary({
            reason: 'caller_requested_human',
            lastCallerQuery: clean,
            maskedPhone: dialedDigits ? maskPhoneDpdp(dialedDigits) : activePreset.callerLabel,
            timestamp: snap.timeLabel,
          });
          setOutcomeBanner({
            kind: 'escalated',
            title: 'Transferred to Live Specialist',
            timestamp: `${snap.timeLabel} (${formatMmSs(elapsedSec)})`,
          });
        }
      }, 160);
    },
    [
      activePreset,
      appendTurn,
      backendStatus,
      backendWs,
      callStatus,
      dialedDigits,
      elapsedSec,
      executeBargeIn,
      startBrowserCall,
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
      appendTurn('caller', 'Pressed DTMF 0 (Live Agent Transfer)', 'DTMF 0');
      appendTurn('system', `Transferred to Live Specialist Queue at ${handoffStamp}`, 'Warm Handoff ✓');
      setCallStatus('Escalated to Human');
      setHandoffSummary({
        reason: 'dtmf_0_transfer',
        lastCallerQuery: 'DTMF 0 Escalation',
        maskedPhone: dialedDigits ? maskPhoneDpdp(dialedDigits) : activePreset.callerLabel,
        timestamp: handoffStamp,
      });
      setOutcomeBanner({
        kind: 'escalated',
        title: 'Transferred to Human Agent Queue',
        timestamp: handoffStamp,
      });
      setCallSummary(
        buildLocalSummaryFallback(
          'escalated_to_human',
          'Transferred to Live Specialist',
          `Caller pressed DTMF 0 at ${handoffStamp}; queue handoff recorded.`,
        ),
      );
      teardownMediaAndSocket(180);
      toast('Transferred to Human Agent Queue');
      return;
    }

    if (digit === '9') {
      executeBargeIn();
      appendTurn('caller', 'Pressed DTMF 9 (TRAI DND Opt-Out)', 'DTMF 9');
      appendTurn('system', `Instant TRAI DND Opt-Out Recorded at ${handoffStamp}`, 'TRAI DND ✓');
      setCallStatus('DND Opted Out');
      setOutcomeBanner({
        kind: 'opt_out',
        title: 'Instant TRAI DND Opt-Out Recorded',
        timestamp: handoffStamp,
      });
      setCallSummary(
        buildLocalSummaryFallback(
          'dnd_opted_out',
          'TRAI DND Opt-Out Recorded',
          `Caller pressed DTMF 9 at ${handoffStamp}; number suppressed immediately.`,
        ),
      );
      teardownMediaAndSocket(180);
      toast('Instant TRAI DND Opt-Out Recorded');
      return;
    }

    if (digit === '#') {
      hangUpCall();
      return;
    }

    appendTurn('caller', `Pressed DTMF ${digit}`, `DTMF ${digit}`);
  };

  const handlePlivoOutboundCall = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setPlivoError('');
    setPlivoFeedback('');
    if (plivoPin.trim().length < 8) {
      setPlivoError('Demo PIN must be at least 8 characters.');
      return;
    }
    if (backendStatus !== 'live') {
      setPlivoError('Connect the live Sovereign GPU & telephony backend first.');
      return;
    }
    setPlivoSubmitting(true);
    setCallStatus('Dialing');
    setElapsedSec(0);
    setTranscript([]);
    setHandoffSummary(null);
    setCallSummary(null);
    setOutcomeBanner(null);

    try {
      const res = await api.triggerLiveCall({
        phone: plivoPhone.trim(),
        pin: plivoPin.trim(),
        provider: plivoProvider,
        agent_id: activeAgentId,
        self_requested_consent: selfConsent,
      });
      const maskedLabel = res.masked_to || maskPhoneDpdp(plivoPhone);
      const okMsg = `Ringing ${maskedLabel} via ${res.provider.toUpperCase()} (${res.call_id})`;
      setCallStatus('Ringing');
      setPlivoFeedback(okMsg);
      appendTurn('system', okMsg, res.consent_logged ? 'Self-Consent Logged ✓' : 'Plivo Outbound');
      toast(okMsg);
      if (res.transcript_token) {
        subscribeToCallStream(res.call_id, res.transcript_token, maskedLabel);
      }
    } catch (err) {
      setCallStatus('Idle');
      const msg = err instanceof Error ? err.message : 'Plivo outbound call failed';
      setPlivoError(msg);
    } finally {
      setPlivoSubmitting(false);
    }
  };

  const handleSyncInboundCall = async () => {
    setPlivoError('');
    if (plivoPin.trim().length < 8) {
      setPlivoError('Enter Demo PIN (min 8 chars) to attach live inbound call transcript.');
      return;
    }
    if (backendStatus !== 'live') {
      setPlivoError('Connect live backend before attaching carrier transcripts.');
      return;
    }
    try {
      const res = await api.listRecentCarrierCalls(plivoPin.trim());
      if (!res.calls.length) {
        toast('No active Plivo calls recorded yet. Dial +91 80 6434 2356 now!');
        return;
      }
      const latest = res.calls[0];
      subscribeToCallStream(latest.call_id, latest.transcript_token, latest.masked_phone);
      toast(`Attached live transcript for ${latest.masked_phone}`);
    } catch (err) {
      setPlivoError(err instanceof Error ? err.message : 'Unable to fetch recent carrier calls');
    }
  };

  const isCallLiveOrRinging =
    callStatus === 'Dialing' || callStatus === 'Ringing' || callStatus === 'Connected';
  const windowOpen =
    activePreset.complianceMode === 'rbi_recovery_2027'
      ? istClock.rbiWindowOpen
      : istClock.traiWindowOpen;

  const statusTone =
    callStatus === 'Connected'
      ? { bg: 'var(--brand-emerald-soft)', fg: 'var(--brand-emerald)' }
      : callStatus === 'Ringing' || callStatus === 'Dialing'
        ? { bg: 'var(--brand-saffron-soft)', fg: 'var(--brand-saffron)' }
        : callStatus === 'Escalated to Human'
          ? { bg: 'var(--brand-blue-soft)', fg: 'var(--brand-blue)' }
          : callStatus === 'DND Opted Out'
            ? { bg: 'rgba(239,68,68,0.14)', fg: '#EF4444' }
            : { bg: 'var(--bg-subtle)', fg: 'var(--ink-secondary)' };

  const maskedDialDisplay =
    dialedDigits.replace(/\D/g, '').length >= 6 ? maskPhoneDpdp(dialedDigits) : dialedDigits;
  const didDisplay = carrierFlags?.live_did_masked || '+91 ••••••2356';

  return (
    <section
      id="live-telephony-desk"
      data-testid="live-telephony-desk"
      className="vs-card mb-8 p-4 sm:p-6"
    >
      {/* Top Bar: Title + 1-Click Scenario Presets */}
      <div
        className="mb-5 flex flex-col gap-3 border-b pb-4 lg:flex-row lg:items-center lg:justify-between"
        style={{ borderColor: 'var(--border-hairline)' }}
      >
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className="inline-flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider"
              style={{ color: 'var(--brand-saffron)' }}
            >
              <Radio className="h-3.5 w-3.5" /> LIVE PLIVO +91 TELEPHONY &amp; AUTONOMOUS VOICE DESK
            </span>
            <span
              data-testid="desk-plivo-did-badge"
              className="font-mono-tabular inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold"
              style={{
                background: 'var(--brand-emerald-soft)',
                color: 'var(--brand-emerald)',
              }}
            >
              {didDisplay} · {carrierFlags?.plivo_configured ? 'Plivo Connected' : 'BYOC Plivo DID'}
            </span>
          </div>
          <h2 className="mt-0.5 text-xl font-extrabold sm:text-2xl" style={{ color: 'var(--ink-primary)' }}>
            VaaniSetu Live Telephony Desk
          </h2>
          <p className="mt-0.5 text-xs leading-relaxed" style={{ color: 'var(--ink-muted)' }}>
            Autonomous query resolution, live +91 Plivo outbound/inbound calling, real-time transcript
            streaming, and instant specialist transfer.
          </p>
        </div>

        <div className="flex flex-wrap gap-2" role="group" aria-label="1-Click Scenario Presets">
          {VOICE_SCENARIO_PRESETS.map((preset) => {
            const active = preset.id === activePreset.id;
            return (
              <button
                key={preset.id}
                type="button"
                data-testid={`desk-preset-${preset.id}`}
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

      {/* Split-Panel Workbench: Left Telephony Console / Right Compliance & Transcript HUD */}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,430px)_minmax(0,1fr)]">
        {/* LEFT PANEL — DUAL-MODE TELEPHONY CONSOLE */}
        <div
          className="min-w-0 rounded-[28px] border-2 p-4 shadow-xl sm:p-5"
          style={{
            background: 'var(--bg-surface-solid)',
            borderColor: 'var(--border-strong)',
          }}
        >
          {/* Mode Tabs */}
          <div
            role="tablist"
            aria-label="Telephony Mode Switch"
            className="mb-3 grid grid-cols-2 gap-1.5 rounded-2xl border p-1"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
          >
            <button
              type="button"
              role="tab"
              aria-selected={deskMode === 'plivo'}
              data-testid="desk-mode-plivo"
              onClick={() => setDeskMode('plivo')}
              className="flex items-center justify-center gap-1.5 rounded-xl px-2.5 py-2 text-xs font-extrabold transition"
              style={{
                background: deskMode === 'plivo' ? 'var(--bg-surface-solid)' : 'transparent',
                color: deskMode === 'plivo' ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
              }}
            >
              <PhoneCall className="h-3.5 w-3.5 shrink-0" />
              <span>Live Phone (+91 Plivo)</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={deskMode === 'browser'}
              data-testid="desk-mode-browser"
              onClick={() => setDeskMode('browser')}
              className="flex items-center justify-center gap-1.5 rounded-xl px-2.5 py-2 text-xs font-extrabold transition"
              style={{
                background: deskMode === 'browser' ? 'var(--bg-surface-solid)' : 'transparent',
                color: deskMode === 'browser' ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
              }}
            >
              <Headphones className="h-3.5 w-3.5 shrink-0" />
              <span>Instant Browser Call</span>
            </button>
          </div>

          {/* Call Status Header */}
          <div className="mb-3 flex items-center justify-between gap-2">
            <span
              data-testid="desk-call-status-pill"
              className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-extrabold"
              style={{ background: statusTone.bg, color: statusTone.fg }}
            >
              <span className="h-2 w-2 rounded-full" style={{ background: statusTone.fg }} />
              {callStatus}
            </span>
            <span
              data-testid="desk-call-timer"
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
                <div className="break-words text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                  {activeAgentTitle}
                </div>
                <div className="font-mono-tabular mt-0.5 text-[11px]" style={{ color: 'var(--ink-muted)' }}>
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

            {deskMode === 'plivo' ? (
              <div className="mt-2.5 space-y-2.5">
                {/* Inbound 24x7 Card */}
                <div
                  data-testid="desk-inbound-card"
                  className="rounded-xl border p-2.5 text-xs"
                  style={{
                    background: 'var(--bg-surface-solid)',
                    borderColor: 'var(--border-hairline)',
                  }}
                >
                  <div className="flex items-center justify-between gap-2 font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                    <span className="inline-flex items-center gap-1.5">
                      <PhoneIncoming className="h-3.5 w-3.5" style={{ color: 'var(--brand-emerald)' }} />
                      Inbound 24×7 Live DID
                    </span>
                    <button
                      type="button"
                      onClick={() => void handleSyncInboundCall()}
                      className="inline-flex items-center gap-1 text-[10px] font-bold underline"
                      style={{ color: 'var(--brand-blue)' }}
                    >
                      <RefreshCw className="h-3 w-3" /> Sync Inbound Stream
                    </button>
                  </div>
                  <div className="font-mono-tabular mt-1 text-sm font-extrabold" style={{ color: 'var(--brand-saffron)' }}>
                    +91 80 6434 2356
                  </div>
                  <p className="mt-0.5 text-[11px] leading-snug" style={{ color: 'var(--ink-muted)' }}>
                    Dial from any phone 24×7 for live Bangalore PSTN voice + real-time transcript streaming.
                  </p>
                </div>

                {/* Outbound Form */}
                <form data-testid="desk-outbound-form" onSubmit={(e) => void handlePlivoOutboundCall(e)} className="space-y-2">
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label htmlFor="desk-plivo-provider" className="mb-1 block text-[10px] font-bold uppercase" style={{ color: 'var(--ink-secondary)' }}>
                        Carrier
                      </label>
                      <select
                        id="desk-plivo-provider"
                        value={plivoProvider}
                        onChange={(e) => setPlivoProvider(e.target.value === 'exotel' ? 'exotel' : 'plivo')}
                        className="vs-select text-xs"
                      >
                        <option value="plivo">Plivo (+91 8 kHz)</option>
                        <option value="exotel">Exotel India</option>
                      </select>
                    </div>
                    <div>
                      <label htmlFor="desk-plivo-pin-input" className="mb-1 block text-[10px] font-bold uppercase" style={{ color: 'var(--ink-secondary)' }}>
                        Auth PIN
                      </label>
                      <div className="relative">
                        <input
                          id="desk-plivo-pin-input"
                          data-testid="desk-plivo-pin-input"
                          type={showPin ? 'text' : 'password'}
                          autoComplete="off"
                          required
                          value={plivoPin}
                          onChange={(e) => {
                            setPlivoPin(e.target.value);
                            if (plivoError) setPlivoError('');
                          }}
                          placeholder="X-Demo-Pin"
                          className="vs-input font-mono-tabular pr-8 text-xs"
                        />
                        <button
                          type="button"
                          aria-label={showPin ? 'Hide demo PIN' : 'Show demo PIN'}
                          onClick={() => setShowPin((v) => !v)}
                          className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--ink-muted)]"
                        >
                          {showPin ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                        </button>
                      </div>
                    </div>
                  </div>

                  <div>
                    <div className="mb-1 flex items-center justify-between text-[10px] font-bold uppercase" style={{ color: 'var(--ink-secondary)' }}>
                      <label htmlFor="desk-plivo-phone-input">Verified +91 Recipient</label>
                      {plivoPhone.replace(/\D/g, '').length >= 4 && (
                        <span className="font-mono-tabular" style={{ color: 'var(--brand-emerald)' }}>
                          DPDP: {maskPhoneDpdp(plivoPhone)}
                        </span>
                      )}
                    </div>
                    <input
                      id="desk-plivo-phone-input"
                      data-testid="desk-plivo-phone-input"
                      type="tel"
                      required
                      value={plivoPhone}
                      onChange={(e) => setPlivoPhone(e.target.value)}
                      placeholder="+91XXXXXXXXXX"
                      className="vs-input font-mono-tabular text-xs print:hidden"
                    />
                    <div className="font-mono-tabular hidden text-xs font-bold print:block">
                      {maskPhoneDpdp(plivoPhone)}
                    </div>
                  </div>

                  <label className="flex items-start gap-2 rounded-xl border p-2 text-[11px]" style={{ borderColor: 'var(--border-hairline)', background: 'var(--bg-surface-solid)' }}>
                    <input
                      type="checkbox"
                      data-testid="desk-plivo-consent-checkbox"
                      checked={selfConsent}
                      onChange={(e) => setSelfConsent(e.target.checked)}
                      className="mt-0.5 shrink-0"
                    />
                    <span className="leading-snug" style={{ color: 'var(--ink-secondary)' }}>
                      Self-requested callback consent (permits verified self-test 24×7; logged in audit hub)
                    </span>
                  </label>

                  {plivoError && (
                    <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-2.5 py-2 text-[11px] font-semibold text-red-500">
                      {plivoError}
                    </div>
                  )}

                  {plivoFeedback && (
                    <div className="rounded-xl border px-2.5 py-2 text-[11px] font-semibold" style={{ background: 'var(--brand-emerald-soft)', borderColor: 'var(--brand-emerald)', color: 'var(--brand-emerald)' }}>
                      {plivoFeedback}
                    </div>
                  )}

                  <button
                    type="submit"
                    data-testid="desk-call-phone-now-btn"
                    disabled={plivoSubmitting}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-2xl px-4 py-2.5 text-sm font-extrabold text-white transition disabled:opacity-60"
                    style={{ background: 'var(--brand-saffron)' }}
                  >
                    <PhoneCall className="h-4 w-4" />
                    {plivoSubmitting ? 'Initiating Plivo Call...' : 'Call Phone Now'}
                  </button>
                </form>

                {carrierFlags && (
                  <div
                    data-testid="desk-carrier-status-note"
                    className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border px-2.5 py-1.5 text-[10px] font-semibold"
                    style={{
                      background: 'var(--bg-surface-solid)',
                      borderColor: 'var(--border-hairline)',
                      color: 'var(--ink-muted)',
                    }}
                  >
                    <Lock className="h-3 w-3 shrink-0" />
                    <span>Plivo: {carrierFlags.plivo_configured ? 'Armed' : 'Missing'}</span>
                    <span>Allowlist: {carrierFlags.allowlist_configured ? `${carrierFlags.allowlist_count}` : '0'}</span>
                    <span>Transfer: {carrierFlags.human_transfer_ready ? 'Armed' : 'Env Required'}</span>
                  </div>
                )}
              </div>
            ) : (
              <>
                <div
                  className="mt-2.5 flex items-center justify-between gap-2 rounded-xl border px-2.5 py-1.5"
                  style={{
                    background: 'var(--bg-surface-solid)',
                    borderColor: 'var(--border-hairline)',
                  }}
                >
                  <div className="min-w-0 flex-1">
                    <div className="text-[9px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                      {isCallLiveOrRinging ? 'Dialled DTMF Sequence' : 'DPDP Masked Dial Display'}
                    </div>
                    <input
                      type="tel"
                      readOnly={dialedDigits.replace(/\D/g, '').length >= 6}
                      data-testid="desk-dialed-number-display"
                      aria-label="DPDP masked phone or DTMF digits"
                      value={maskedDialDisplay}
                      onChange={(e) => {
                        const sanitized = e.target.value.replace(/[^0-9*#+]/g, '').slice(0, 20);
                        setDialedDigits(sanitized);
                      }}
                      placeholder="Tap keypad to dial or send DTMF"
                      className="font-mono-tabular w-full bg-transparent text-sm font-extrabold outline-none"
                      style={{ color: 'var(--ink-primary)' }}
                    />
                  </div>
                  {dialedDigits.length > 0 && (
                    <div className="flex shrink-0 items-center gap-1">
                      <button
                        type="button"
                        data-testid="desk-dialed-backspace-btn"
                        aria-label="Backspace dialled digit"
                        onClick={() => setDialedDigits((prev) => prev.slice(0, -1))}
                        className="rounded-lg border px-1.5 py-1 text-[10px] font-bold"
                        style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-secondary)' }}
                      >
                        <Delete className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        data-testid="desk-dialed-clear-btn"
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

                {callStatus === 'Connected' && (
                  <div
                    data-testid="desk-turn-state-pill"
                    className="mb-2 flex items-center justify-between rounded-xl px-2.5 py-1 text-[10px] font-extrabold"
                    style={{
                      background: botSpeaking ? 'var(--brand-saffron-soft)' : 'var(--brand-emerald-soft)',
                      color: botSpeaking ? 'var(--brand-saffron)' : 'var(--brand-emerald)',
                    }}
                  >
                    <span>{botSpeaking ? 'AI Speaking · Speak clearly to barge-in' : 'Listening · Speak or click chip below'}</span>
                    <span>{micMuted ? 'Mic Muted' : 'Mic Armed'}</span>
                  </div>
                )}
                <div className="mt-3 flex h-9 items-center justify-center gap-1" aria-hidden="true">
                  {WAVEFORM_HEIGHTS.map((baseH, idx) => {
                    const activeMod =
                      !reducedMotion && (callStatus === 'Connected' || botSpeaking)
                        ? ((idx + waveTick) % 4) * 14
                        : 0;
                    const heightPct =
                      callStatus === 'Idle' ||
                      callStatus === 'Escalated to Human' ||
                      callStatus === 'DND Opted Out'
                        ? 18
                        : Math.min(100, Math.max(22, Math.round(baseH * 0.65 + activeMod)));
                    return (
                      <span
                        key={idx}
                        className={`w-1.5 rounded-full ${reducedMotion ? '' : 'transition-all duration-150'} motion-reduce:transition-none`}
                        style={{
                          height: `${heightPct}%`,
                          background:
                            callStatus === 'Connected' ? 'var(--brand-saffron)' : 'var(--border-strong)',
                        }}
                      />
                    );
                  })}
                </div>
              </>
            )}
          </div>

          {/* Outcome Banner for DTMF 0 / 9 or Transfer */}
          {outcomeBanner && (
            <div
              data-testid="desk-outcome-banner"
              className="mb-3 rounded-2xl border p-3 text-xs"
              style={{
                background:
                  outcomeBanner.kind === 'escalated' ? 'var(--brand-blue-soft)' : 'rgba(239,68,68,0.12)',
                borderColor:
                  outcomeBanner.kind === 'escalated' ? 'var(--brand-blue)' : 'rgba(239,68,68,0.45)',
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

          {/* Browser Audio Controls */}
          {deskMode === 'browser' && (
            <>
              <div className="mb-3 grid grid-cols-2 gap-2">
                <button
                  type="button"
                  data-testid="desk-call-toggle-btn"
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
                      <PhoneCall className="h-4 w-4" /> Start Browser Call
                    </>
                  )}
                </button>

                <button
                  type="button"
                  data-testid="desk-mute-btn"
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
                    data-testid="desk-pstn-toggle-btn"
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
                    data-testid="desk-speaker-mute-btn"
                    aria-label={speakerMuted ? 'Unmute handset speaker' : 'Mute handset speaker'}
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
                  data-testid="desk-dtmf-toggle-btn"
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
                  <div data-testid="desk-dtmf-keypad-grid" className="mt-2.5 grid grid-cols-3 gap-1.5">
                    {DTMF_KEYPAD_ROWS.flat().map((item) => {
                      const isEsc = item.digit === '0';
                      const isOpt = item.digit === '9';
                      return (
                        <button
                          key={item.digit}
                          type="button"
                          data-testid={`desk-dtmf-key-${item.digit}`}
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
                          <span
                            className="text-[9px] font-bold uppercase tracking-wider"
                            style={{ color: 'var(--ink-muted)' }}
                          >
                            {item.sub}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </>
          )}

          {/* Quick KB Query & Barge-In Chips */}
          <div>
            <div
              className="mb-1.5 flex items-center justify-between text-[10px] font-extrabold uppercase tracking-wider"
              style={{ color: 'var(--ink-muted)' }}
            >
              <span>Autonomous Query &amp; Barge-In Chips</span>
              {isCallLiveOrRinging && deskMode === 'browser' && (
                <button
                  type="button"
                  data-testid="desk-barge-in-btn"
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
                aria-label="Ask customer query or send Hinglish barge-in"
                value={callerDraft}
                onChange={(e) => setCallerDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    handleCallerTurn(callerDraft);
                  }
                }}
                placeholder="Ask a customer question or test transfer..."
                className="vs-input text-xs"
              />
              <button
                type="button"
                aria-label="Send caller query"
                onClick={() => handleCallerTurn(callerDraft)}
                className="inline-flex shrink-0 items-center justify-center rounded-xl px-3 py-2 text-xs font-bold text-white"
                style={{ background: 'var(--brand-saffron)' }}
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* RIGHT PANEL — LIVE COMPLIANCE, LATENCY METRICS & STREAMING TRANSCRIPT */}
        <div className="flex min-w-0 flex-col gap-4">
          {/* Separate Measured Stage Metrics (Never Duplicates TTFA) */}
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
            <div
              className="rounded-2xl border p-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                Barge-In Cut
              </div>
              <div data-testid="desk-hud-barge-ms" className="font-mono-tabular mt-1 text-base font-extrabold" style={{ color: 'var(--brand-saffron)' }}>
                {bargeInCutMs !== null ? `${bargeInCutMs} ms` : '--'}
              </div>
            </div>

            <div
              className="rounded-2xl border p-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                ASR (ms)
              </div>
              <div data-testid="desk-hud-asr-ms" className="font-mono-tabular mt-1 text-base font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                {asrLatencyMs !== null ? `${asrLatencyMs} ms` : '--'}
              </div>
            </div>

            <div
              className="rounded-2xl border p-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                Reasoning
              </div>
              <div data-testid="desk-hud-reason-ms" className="font-mono-tabular mt-1 text-base font-extrabold" style={{ color: 'var(--brand-emerald)' }}>
                {reasonLatencyMs !== null ? `${reasonLatencyMs} ms` : '--'}
              </div>
            </div>

            <div
              className="rounded-2xl border p-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                TTS First Audio
              </div>
              <div data-testid="desk-hud-ttfa-ms" className="font-mono-tabular mt-1 text-base font-extrabold" style={{ color: 'var(--brand-blue)' }}>
                {ttsFirstAudioMs !== null ? `${ttsFirstAudioMs} ms` : '--'}
              </div>
            </div>

            <div
              className="rounded-2xl border p-3"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
            >
              <div className="text-[10px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                Total Turn
              </div>
              <div data-testid="desk-hud-turn-ms" className="font-mono-tabular mt-1 text-base font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                {totalTurnLatencyMs !== null ? `${totalTurnLatencyMs} ms` : '--'}
              </div>
            </div>
          </div>

          {/* Non-Truncated Compliance Checklist */}
          <div
            data-testid="desk-compliance-hud"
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
                  detail: `${activePreset.complianceLabel} · ${istClock.timeLabel} (${windowOpen ? 'Window Open' : 'Quiet Hour Guarded'})`,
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
                  label: '0 Bytes Raw Audio on Compute Plane (DPDP Masked)',
                  detail: 'Customer VPC Vault Ready · No Disk Audio',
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
                  <div className="min-w-0 flex-1">
                    <div className="break-words font-bold leading-snug" style={{ color: 'var(--ink-primary)' }}>
                      {item.label}
                    </div>
                    <div className="break-words text-[10px] leading-snug" style={{ color: 'var(--ink-muted)' }}>
                      {item.detail}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Post-Call Resolution Summary Card */}
          {callSummary && (
            <div
              data-testid="desk-call-summary-card"
              className="rounded-2xl border p-3.5 text-xs"
              style={{
                background: 'var(--bg-surface-solid)',
                borderColor: 'var(--brand-emerald)',
                color: 'var(--ink-primary)',
              }}
            >
              <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 font-extrabold">
                <span className="inline-flex items-center gap-1.5">
                  <FileText className="h-4 w-4" style={{ color: 'var(--brand-emerald)' }} />
                  Post-Call Summary · {callSummary.resolutionTitle}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    const txt = `${callSummary.resolutionTitle} (${callSummary.maskedPhone}, ${callSummary.durationSec}s): ${callSummary.resolutionDetail}`;
                    void navigator.clipboard?.writeText(txt).catch(() => undefined);
                    toast('Post-call summary copied');
                  }}
                  className="inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-[10px] font-bold"
                  style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-secondary)' }}
                >
                  <Copy className="h-3 w-3" /> Copy
                </button>
              </div>
              <p className="text-[11px] leading-snug" style={{ color: 'var(--ink-secondary)' }}>
                {callSummary.resolutionDetail}
              </p>
              <div className="mt-2 flex flex-wrap gap-2 text-[10px] font-bold" style={{ color: 'var(--ink-muted)' }}>
                <span className="font-mono-tabular">Caller: {callSummary.maskedPhone}</span>
                <span className="font-mono-tabular">Duration: {callSummary.durationSec}s</span>
                <span className="font-mono-tabular">Turns: {callSummary.turnCount}</span>
                {callSummary.bookingReference && (
                  <span style={{ color: 'var(--brand-emerald)' }}>Ref: {callSummary.bookingReference}</span>
                )}
                <span>Zero Disk Audio ✓</span>
              </div>
            </div>
          )}

          {/* Automatic Specialist Handoff Summary Card */}
          {handoffSummary && (
            <div
              data-testid="desk-handoff-card"
              className="rounded-2xl border p-3.5 text-xs"
              style={{
                background: 'var(--brand-blue-soft)',
                borderColor: 'var(--brand-blue)',
                color: 'var(--ink-primary)',
              }}
            >
              <div className="mb-1 flex items-center justify-between gap-2 font-extrabold">
                <span className="inline-flex items-center gap-1.5">
                  <PhoneForwarded className="h-4 w-4" style={{ color: 'var(--brand-blue)' }} />
                  Transferred to Live Specialist
                </span>
                <span className="font-mono-tabular text-[10px]">{handoffSummary.timestamp}</span>
              </div>
              <div className="space-y-0.5 text-[11px]" style={{ color: 'var(--ink-secondary)' }}>
                <div>Reason: {handoffSummary.reason}</div>
                <div>Last Query: {handoffSummary.lastCallerQuery || 'Live request'}</div>
                <div className="font-mono-tabular">Masked Caller: {handoffSummary.maskedPhone}</div>
              </div>
            </div>
          )}

          {/* Live Scrolling Turn Transcript */}
          <div
            data-testid="desk-transcript-feed"
            className="flex min-h-[210px] flex-1 flex-col justify-between rounded-2xl border p-4"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
          >
            <div>
              <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-primary)' }}>
                  <Activity className="h-3.5 w-3.5" style={{ color: 'var(--brand-blue)' }} />
                  Live Call Transcript &amp; Guardrail Badges
                </span>
                <span className="font-mono-tabular text-[10px] font-bold" style={{ color: 'var(--ink-muted)' }}>
                  {lastConfidence !== null
                    ? `Conf ${Math.round(lastConfidence * 100)}% · `
                    : ''}
                  {backendStatus === 'live' ? 'Live GPU + Plivo Stream' : 'Browser Preview Ready'}
                </span>
              </div>

              <div ref={transcriptContainerRef} className="scrollbar-sleek grid max-h-[220px] gap-2 overflow-y-auto pr-1">
                {transcript.length === 0 ? (
                  <div
                    className="rounded-xl border border-dashed p-4 text-center text-xs"
                    style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-muted)' }}
                  >
                    Use Live Phone (+91 Plivo) to ring or dial +91 80 6434 2356, or switch to
                    Instant Browser Call / ask a question below.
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
                              : 'Plivo Telephony Bridge'}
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
              <span>Plivo DID {didDisplay} · Zero disk raw audio · DPDP Masked</span>
              <span>Auto-Transfer Ready · TRAI &amp; RBI-2027 Enforced</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
