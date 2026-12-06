import { formatLanguageDisplayName, LanguageMeta } from '../../data/languages';
import {
  SmartFrameScenarioSpec,
  drawScenarioCanvas,
} from '../../data/smartFrameScenarios';
import { SmartFrameAnalysisResponse, SmartFrameAnchor } from '../../lib/apiClient';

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
