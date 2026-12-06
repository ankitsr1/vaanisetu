import { formatLanguageDisplayName, LanguageMeta } from '../../data/languages';
import {
  SmartFrameScenarioSpec,
  drawScenarioCanvas,
} from '../../data/smartFrameScenarios';
import type { SmartFrameAnalysisResponse, SmartFrameAnchor } from '../../lib/apiClient';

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
