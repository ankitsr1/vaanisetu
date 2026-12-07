import { SmartFrameAnalysisResponse, VaaniApiClient, isAbortError } from '../../lib/apiClient';
import { preprocessImageForOcr } from '../../lib/imagePreprocess';
import type { DocPipelineStageId, DocProgressStage } from '../doc/DocProcessingProgressBar';

export interface QVisionProgressState {
  active: boolean;
  completed: boolean;
  runKey: number;
  fileName: string;
  stage: DocProgressStage;
  percent: number | null;
  message: string;
  elapsedMs: number | null;
  stageTimings: Partial<Record<DocPipelineStageId, number>>;
}

export const INITIAL_QVISION_PROGRESS: QVisionProgressState = {
  active: false,
  completed: false,
  runKey: 0,
  fileName: 'frame.jpg',
  stage: 'uploading',
  percent: null,
  message: '',
  elapsedMs: null,
  stageTimings: {},
};

const VALID_STAGES = new Set<DocPipelineStageId>([
  'uploading',
  'enhancing',
  'ocr',
  'vlm_verify',
  'finalizing',
]);

export function toDocProgressStage(raw?: string): DocPipelineStageId {
  if (raw && VALID_STAGES.has(raw as DocPipelineStageId)) {
    return raw as DocPipelineStageId;
  }
  return 'ocr';
}

export function resolveQVisionGroundingText(
  analysis: SmartFrameAnalysisResponse | null,
  fallbackInsight: string,
): string {
  if (!analysis) return fallbackInsight;
  const raw = analysis.contextual_grounding as unknown;
  if (typeof raw === 'string' && raw.trim()) return raw.trim();
  if (raw && typeof raw === 'object' && 'safety_summary' in raw) {
    const s = String((raw as { safety_summary?: string }).safety_summary || '').trim();
    if (s) return s;
  }
  return analysis.translated_summary || analysis.scene_summary || fallbackInsight;
}

export function shouldSuppressDuplicateAnchor(
  anc: { source_text: string; translated_text: string },
  translateEnabled: boolean,
): boolean {
  if (!translateEnabled) return true;
  return anc.source_text.trim().toLowerCase() === anc.translated_text.trim().toLowerCase();
}

export async function prepareQVisionPayloadBlob(blobOrFile: File | Blob): Promise<File | Blob> {
  if (blobOrFile instanceof File) {
    try {
      const prep = await preprocessImageForOcr(blobOrFile);
      return prep.file;
    } catch {
      return blobOrFile;
    }
  }
  return blobOrFile;
}

export async function runLiveQVisionStreamScan(opts: {
  api: VaaniApiClient;
  payloadBlob: File | Blob;
  targetLang: string;
  scenarioId: string;
  redactPii: boolean;
  translateEnabled: boolean;
  forceAutoCrop: boolean;
  signal: AbortSignal;
  onStageEvent: (ev: {
    stage?: string;
    percent?: number;
    message?: string;
    elapsed_ms?: number;
    duration_ms?: number;
  }) => void;
}): Promise<SmartFrameAnalysisResponse> {
  const prepared = await prepareQVisionPayloadBlob(opts.payloadBlob);
  try {
    return await opts.api.analyzeSmartFrameStream(prepared, {
      targetLang: opts.targetLang,
      scenario: opts.scenarioId,
      redactPii: opts.redactPii,
      translateEnabled: opts.translateEnabled,
      forceAutoCrop: opts.forceAutoCrop,
      speakCue: false,
      signal: opts.signal,
      onStage: opts.onStageEvent,
    });
  } catch (err) {
    if (isAbortError(err)) throw err;
    throw err;
  }
}
