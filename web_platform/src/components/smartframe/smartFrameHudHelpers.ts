import { useEffect, useState } from 'react';
import { formatLanguageDisplayName, LanguageMeta } from '../../data/languages';
import {
  LOCALIZED_SCENARIO_COPY,
  resolveLocalizedChipReply,
  resolveLocalizedScenarioInsight,
} from '../../data/smartFrameLocalizedCopy';
import {
  SmartFrameScenarioId,
  SmartFrameScenarioSpec,
  drawScenarioCanvas,
  resolveScenarioAnchorTranslation,
} from '../../data/smartFrameScenarios';
import {
  DEMO_TURNS_FOR_ENGLISH,
  DEMO_TURNS_FOR_INDIC,
  SCENARIO_ENRICHMENTS,
} from '../../data/smartFrameTranslatePresets';
import { usePlatform } from '../../context/usePlatform';
import type { SmartFrameAnalysisResponse, SmartFrameAnchor } from '../../lib/apiClient';

export function resolveInitialQTranslateTurn(targetLang: string, langName: string): {
  srcTag: string;
  src: string;
  tx: string;
  metrics: string;
} {
  if (targetLang.trim().toLowerCase() === 'en') {
    const sample = DEMO_TURNS_FOR_ENGLISH[0];
    return {
      srcTag: 'Hindi · Auto-LID',
      src: sample.text,
      tx: sample.enFallback,
      metrics: 'Noise Shield ON · Vaani-Bridge™ · 0 B Disk',
    };
  }
  const sample = DEMO_TURNS_FOR_INDIC[0];
  return {
    srcTag: 'English · Auto-LID',
    src: sample.text,
    tx: sample.previewByLang[targetLang] ?? `${langName}: ${sample.text}`,
    metrics: 'Noise Shield ON · Vaani-Bridge™ · 0 B Disk',
  };
}

export function useLocalizedScenarioCopy(
  scenarioId: SmartFrameScenarioId,
  targetLang: string,
): {
  localizedInsight: string;
  resolveChipAnswer: (question: string, englishFallback: string) => string;
} {
  const { api, backendStatus } = usePlatform();
  const [liveState, setLiveState] = useState<{
    key: string;
    insight: string;
    replies: Record<string, string>;
  } | null>(null);

  const code = targetLang.trim().toLowerCase();
  const key = `${scenarioId}:${code}`;
  const entry = LOCALIZED_SCENARIO_COPY[scenarioId];
  const hasStatic = Boolean(entry?.insights[code as keyof typeof entry.insights]);

  useEffect(() => {
    if (backendStatus !== 'live' || hasStatic || code === 'en') return;
    const englishInsight = SCENARIO_ENRICHMENTS[scenarioId]?.insight || '';
    if (!englishInsight) return;

    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      const translateAll = async () => {
        try {
          const insRes = await api.translateStudioText(
            {
              text: englishInsight,
              src_lang: 'en',
              target_lang: code,
              mode: 'translate',
              domain: 'general',
              tone: 'neutral',
            },
            controller.signal,
          );
          const chips = SCENARIO_ENRICHMENTS[scenarioId]?.chips ?? [];
          const replyPairs = await Promise.all(
            chips.map(async (chip) => {
              const r = await api.translateStudioText(
                {
                  text: chip.previewReply,
                  src_lang: 'en',
                  target_lang: code,
                  mode: 'translate',
                  domain: 'general',
                  tone: 'neutral',
                },
                controller.signal,
              );
              return [chip.question, r.output_text || chip.previewReply] as const;
            }),
          );
          if (!controller.signal.aborted) {
            setLiveState({
              key,
              insight: insRes.output_text || englishInsight,
              replies: Object.fromEntries(replyPairs),
            });
          }
        } catch {
          // Keep synchronous catalog fallback cleanly
        }
      };
      void translateAll();
    }, 100);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [api, backendStatus, code, hasStatic, key, scenarioId]);

  const activeOverride = liveState?.key === key ? liveState : null;
  const localizedInsight = resolveLocalizedScenarioInsight(
    scenarioId,
    code,
    activeOverride?.insight,
  );
  const resolveChipAnswer = (question: string, englishFallback: string): string =>
    resolveLocalizedChipReply(
      scenarioId,
      question,
      code,
      englishFallback,
      activeOverride?.replies[question],
    );

  return { localizedInsight, resolveChipAnswer };
}

export function buildQVisionPreviewAnchors(
  scenario: SmartFrameScenarioSpec,
  targetLang: string,
  langMeta: LanguageMeta,
): SmartFrameAnchor[] {
  const enrich = SCENARIO_ENRICHMENTS[scenario.id];
  const isEnglishTarget = targetLang.trim().toLowerCase() === 'en';
  return scenario.anchors.map((a, idx) => ({
    anchor_id: a.anchor_id,
    bbox: a.bbox,
    source_text: isEnglishTarget ? enrich.indicSources[idx] ?? a.source_text : a.source_text,
    translated_text: resolveScenarioAnchorTranslation(a, targetLang, langMeta),
    confidence: 0.96,
    z_depth_m: a.z_depth_m,
  }));
}

export async function playSmartFrameTts(opts: {
  text: string;
  targetLang: string;
  langName: string;
  backendStatus: string;
  api: {
    synthesizeStudioPreview: (req: {
      text: string;
      target_lang: string;
      voice_persona: string;
      pace: number;
      pitch: number;
    }) => Promise<{ audio_wav_b64?: string }>;
  };
  audio: { ensureContext: () => void; playBase64Wav: (b64: string) => void };
  toast: (msg: string) => void;
}): Promise<string> {
  const { text, targetLang, langName, backendStatus, api, audio, toast } = opts;
  audio.ensureContext();
  if (backendStatus === 'live') {
    try {
      const tts = await api.synthesizeStudioPreview({
        text,
        target_lang: targetLang,
        voice_persona: 'charvi',
        pace: 1.0,
        pitch: 0.0,
      });
      if (tts.audio_wav_b64) {
        audio.playBase64Wav(tts.audio_wav_b64);
        return tts.audio_wav_b64;
      }
    } catch {
      // Fall back to toast notification below
    }
  }
  toast(`Speaking 24 kHz (${langName}): ${text.slice(0, 72)}`);
  return '';
}

export function captureVideoOrCanvasBlob(
  cameraActive: boolean,
  videoEl: HTMLVideoElement | null,
  canvasEl: HTMLCanvasElement | null,
  scenario: SmartFrameScenarioSpec,
): Promise<Blob | null> {
  return new Promise((resolve) => {
    const work = document.createElement('canvas');
    work.width = 960;
    work.height = 540;
    const ctx = work.getContext?.('2d');
    if (!ctx || typeof work.toBlob !== 'function') {
      resolve(null);
      return;
    }
    if (cameraActive && videoEl && videoEl.readyState >= 2) {
      ctx.drawImage(videoEl, 0, 0, work.width, work.height);
    } else if (canvasEl) {
      drawScenarioCanvas(canvasEl, scenario);
      ctx.drawImage(canvasEl, 0, 0, work.width, work.height);
    }
    work.toBlob((blob) => resolve(blob), 'image/jpeg', 0.85);
  });
}

export function buildSmartFramePreviewResult(
  scenario: SmartFrameScenarioSpec,
  targetLang: string,
  langMeta: LanguageMeta,
  previewAnchors: SmartFrameAnchor[],
): {
  result: SmartFrameAnalysisResponse;
  logs: Array<{ tag: string; msg: string }>;
} {
  const langLabel = formatLanguageDisplayName(langMeta);
  const logs = [
    { tag: 'Q-Vision AI', msg: `POV simulation locked ${previewAnchors.length} anchors (0 B disk)` },
    { tag: 'Q-Translate AI', msg: `Aligned signage into ${langLabel}` },
    { tag: 'Q-AR Nexus', msg: `Interactive POV preview refreshed for ${scenario.shortLabel}` },
  ];
  return {
    logs,
    result: {
      scenario: scenario.id,
      detected_format: 'jpeg',
      target_lang: targetLang,
      target_language_name: langMeta.name,
      ocr_engine: 'interactive_hud_preview',
      objects: scenario.detectedObjects,
      ocr_anchors: previewAnchors,
      spatial_cues: [
        {
          cue_id: 'cue_preview',
          severity: scenario.id === 'industrial' ? 'warning' : 'ok',
          title: `${scenario.badge} · Spatial Lock`,
          detail: previewAnchors[0]?.translated_text ?? scenario.subtitle,
        },
      ],
      scene_summary: previewAnchors.map((a) => a.source_text).join(' | '),
      translated_summary: previewAnchors.map((a) => a.translated_text).join(' | '),
      redacted_count: scenario.id === 'medical_opd' ? 1 : 0,
      stage_ms: { preprocess_ms: 4.2, detect_ms: 8.6, ocr_ms: 48.0, mt_ms: 36.0, total_ms: 96.8 },
      bytes_stored_on_disk: 0,
      ar_cog_sync_log: logs,
    },
  };
}

export function resolveHudSubtitleSrcLang(targetLang: string, scenario: SmartFrameScenarioSpec): string {
  if (targetLang.trim().toLowerCase() !== 'en') return 'en';
  const tag = scenario.spokenIndicSourceForEn.langTag;
  if (tag.startsWith('Telugu')) return 'te';
  if (tag.startsWith('Tamil')) return 'ta';
  return 'hi';
}

export function sendHudPose6DofFrame(
  ws: WebSocket | null,
  pose: { yaw: number; pitch: number; roll: number },
): boolean {
  if (!ws || ws.readyState !== WebSocket.OPEN) return false;
  ws.send(JSON.stringify({ type: 'pose_6dof', yaw: pose.yaw, pitch: pose.pitch, roll: pose.roll }));
  return true;
}
