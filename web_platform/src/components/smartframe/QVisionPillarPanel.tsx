import React, { useEffect, useRef, useState } from 'react';
import { Eye, Sparkles, Volume2 } from 'lucide-react';
import { formatLanguageDisplayName, getLanguageMeta } from '../../data/languages';
import {
  SmartFrameScenarioId,
  SmartFrameScenarioSpec,
  drawScenarioCanvas,
} from '../../data/smartFrameScenarios';
import { SCENARIO_ENRICHMENTS } from '../../data/smartFrameTranslatePresets';
import { SmartFrameAnalysisResponse, isAbortError } from '../../lib/apiClient';
import { usePlatform } from '../../context/usePlatform';
import {
  buildQVisionPreviewAnchors,
  buildSmartFramePreviewResult,
  captureVideoOrCanvasBlob,
  playSmartFrameTts,
  useLocalizedScenarioCopy,
} from './smartFrameHudHelpers';
import {
  INITIAL_QVISION_PROGRESS,
  QVisionProgressState,
  resolveQVisionGroundingText,
  runLiveQVisionStreamScan,
  shouldSuppressDuplicateAnchor,
  toDocProgressStage,
} from './qvisionScanHelpers';
import { SmartFrameScenarioStrip } from './SmartFramePillarTabs';
import { SmartGlasses3DFrame } from './SmartGlasses3DFrame';
import { DocProcessingProgressBar } from '../doc/DocProcessingProgressBar';
import { DocStructuredExtractCard } from '../doc/DocStructuredExtractCard';
import { QVisionToolbar } from './QVisionToolbar';
import { SmartFrameUseCaseActions } from './SmartFrameUseCaseActions';

interface QVisionPillarPanelProps {
  scenario: SmartFrameScenarioSpec;
  onSelectScenario: (id: SmartFrameScenarioId) => void;
  targetLang: string;
  analysis: SmartFrameAnalysisResponse | null;
  onAnalysisResult: (res: SmartFrameAnalysisResponse) => void;
  onPushSyncLog: (tag: string, msg: string) => void;
  showDevControls: boolean;
}

export const QVisionPillarPanel: React.FC<QVisionPillarPanelProps> = ({
  scenario,
  onSelectScenario,
  targetLang,
  analysis,
  onAnalysisResult,
  onPushSyncLog,
  showDevControls,
}) => {
  const { api, audio, backendStatus, refreshKV, toast, use3D } = usePlatform();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const scanAbortRef = useRef<AbortController | null>(null);

  const [cameraActive, setCameraActive] = useState(false);
  const [redactPii, setRedactPii] = useState(false);
  const [translateEnabled, setTranslateEnabled] = useState(true);
  const [progress, setProgress] = useState<QVisionProgressState>(INITIAL_QVISION_PROGRESS);
  const [selectedObjId, setSelectedObjId] = useState<string>('');
  const [uploadedPreviewUrl, setUploadedPreviewUrl] = useState<string>('');
  const [uploadedFile, setUploadedFile] = useState<File | null>(null);

  const langMeta = getLanguageMeta(targetLang);
  const langName = formatLanguageDisplayName(langMeta);
  const enrich = SCENARIO_ENRICHMENTS[scenario.id];
  const { localizedInsight } = useLocalizedScenarioCopy(scenario.id, targetLang);
  const isEnglishTarget = targetLang.trim().toLowerCase() === 'en';

  useEffect(() => {
    if (!cameraActive && !uploadedPreviewUrl && canvasRef.current) {
      drawScenarioCanvas(canvasRef.current, scenario, isEnglishTarget ? enrich.indicSources : undefined);
    }
  }, [cameraActive, enrich.indicSources, isEnglishTarget, scenario, uploadedPreviewUrl]);

  useEffect(() => {
    return () => {
      scanAbortRef.current?.abort();
      streamRef.current?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  useEffect(() => {
    return () => {
      if (uploadedPreviewUrl && typeof URL.revokeObjectURL === 'function') {
        URL.revokeObjectURL(uploadedPreviewUrl);
      }
    };
  }, [uploadedPreviewUrl]);

  const toggleCamera = async () => {
    if (cameraActive) {
      streamRef.current?.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
      setCameraActive(false);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: { ideal: 960 }, height: { ideal: 540 } },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await Promise.resolve(videoRef.current.play()).catch(() => undefined);
      }
      setUploadedPreviewUrl('');
      setUploadedFile(null);
      setCameraActive(true);
    } catch {
      toast('Camera unavailable — pick any preset scene or upload a photo.');
    }
  };

  const previewAnchors = buildQVisionPreviewAnchors(scenario, targetLang, langMeta);

  const runScan = async (overrideFile?: File, forceAutoCrop = true) => {
    scanAbortRef.current?.abort();
    const ctrl = new AbortController();
    scanAbortRef.current = ctrl;
    const targetFile = overrideFile ?? uploadedFile;
    const runId = Date.now();
    const t0 = performance.now();
    setProgress({
      active: true,
      completed: false,
      runKey: runId,
      fileName: targetFile?.name || 'scene_frame.jpg',
      stage: 'uploading',
      percent: 14,
      message: 'Validating frame in RAM (0 B disk)...',
      elapsedMs: null,
      stageTimings: {},
    });
    audio.ensureContext();
    try {
      const payloadBlob = targetFile ?? (await captureVideoOrCanvasBlob(cameraActive, videoRef.current, canvasRef.current, scenario));
      if (backendStatus === 'live' && payloadBlob) {
        const res = await runLiveQVisionStreamScan({
          api,
          payloadBlob,
          targetLang,
          scenarioId: scenario.id,
          redactPii,
          translateEnabled,
          forceAutoCrop,
          signal: ctrl.signal,
          onStageEvent: (ev) => {
            const st = toDocProgressStage(ev.stage);
            setProgress((prev) => ({
              ...prev,
              stage: st,
              percent: ev.percent ?? prev.percent,
              message: ev.message || prev.message,
              stageTimings: ev.duration_ms ? { ...prev.stageTimings, [st]: ev.duration_ms } : prev.stageTimings,
            }));
          },
        });
        if (ctrl.signal.aborted) return;
        if (scanAbortRef.current === ctrl) scanAbortRef.current = null;
        onAnalysisResult(res);
        res.ar_cog_sync_log?.forEach((l) => onPushSyncLog(l.tag, l.msg));
        setProgress((prev) => ({
          ...prev,
          active: false,
          completed: true,
          stage: 'completed',
          percent: 100,
          elapsedMs: Math.round(res.stage_ms?.total_ms || performance.now() - t0),
          message: 'Completed 100% · Clean Output Ready',
        }));
        toast(`Extracted ${Object.keys(res.extracted_data || {}).length || res.ocr_anchors.length} fields in ${Math.round(res.stage_ms.total_ms)} ms`);
        return;
      }
    } catch (err) {
      if (isAbortError(err)) {
        setProgress((prev) => ({ ...prev, active: false, completed: false }));
        toast('Scan cancelled');
        return;
      }
      toast(err instanceof Error ? err.message : 'Used interactive preview');
    }
    const preview = buildSmartFramePreviewResult(scenario, targetLang, langMeta, previewAnchors);
    onAnalysisResult(preview.result);
    preview.logs.forEach((l) => onPushSyncLog(l.tag, l.msg));
    setProgress((prev) => ({ ...prev, active: false, completed: true, stage: 'completed', percent: 100, elapsedMs: Math.round(performance.now() - t0), message: 'Interactive Preview Complete' }));
  };

  const hearSignAloud = async (textToSpeak: string) => {
    await playSmartFrameTts({ text: textToSpeak, targetLang, langName, backendStatus, api, audio, toast });
  };

  const handleUploadFile = (file: File) => {
    if (uploadedPreviewUrl && typeof URL.revokeObjectURL === 'function') {
      URL.revokeObjectURL(uploadedPreviewUrl);
    }
    const objUrl = typeof URL.createObjectURL === 'function' ? URL.createObjectURL(file) : '';
    setUploadedPreviewUrl(objUrl);
    setUploadedFile(file);
    setCameraActive(false);
    void runScan(file, true);
  };

  const hasStructuredExtract = Boolean(analysis && (analysis.extracted_data || analysis.clean_plain_text));
  const activeAnchors = analysis?.ocr_anchors ?? previewAnchors;
  const activeObjects = analysis?.objects ?? scenario.detectedObjects;
  const previewSrc = analysis?.cropped_preview_b64 || uploadedPreviewUrl;
  const groundingText = resolveQVisionGroundingText(analysis, localizedInsight);
  const statusBadge = analysis ? `${analysis.gpu_engine_used ?? analysis.ocr_engine} · ${Math.round(analysis.stage_ms?.total_ms ?? 0)} ms` : '0 AGPL · RAM-Only';

  return (
    <div data-testid="qvision-pillar-panel" className="vs-card p-5 sm:p-6">
      <QVisionToolbar cameraActive={cameraActive} onToggleCamera={() => void toggleCamera()} onFileSelected={handleUploadFile} translateEnabled={translateEnabled} onToggleTranslate={() => setTranslateEnabled((v) => !v)} langName={langName} redactPii={redactPii} onTogglePii={() => setRedactPii((v) => !v)} scanning={progress.active} onRunScan={() => void runScan()} />

      <SmartFrameScenarioStrip activeId={scenario.id} inactive={Boolean(uploadedPreviewUrl || hasStructuredExtract)} onSelect={(id) => { setUploadedPreviewUrl(''); setUploadedFile(null); onSelectScenario(id); }} />
      <DocProcessingProgressBar active={progress.active} completed={progress.completed} runKey={progress.runKey} fileName={progress.fileName} stage={progress.stage} statusMessage={progress.message} serverPercent={progress.percent} elapsedMs={progress.elapsedMs} stageTimings={progress.stageTimings} onCancel={() => scanAbortRef.current?.abort()} onDismiss={() => setProgress((p) => ({ ...p, completed: false }))} />

      <div className="grid gap-5 lg:grid-cols-[1.15fr_0.85fr]">
        <div className="flex flex-col gap-3">
          <SmartGlasses3DFrame pillar="q-vision" targetLangLabel={translateEnabled ? langName : 'Original'} enable3D={use3D} isLiveCamera={cameraActive} isActiveStream={progress.active} statusBadge={statusBadge}>
            <div className="relative aspect-[16/9] overflow-hidden rounded-xl bg-[#091122]">
              {previewSrc ? (
                <img src={previewSrc} alt="Auto-cropped optical scene preview" className="h-full w-full object-contain" />
              ) : (
                <>
                  <video ref={videoRef} muted playsInline className={`h-full w-full object-cover ${cameraActive ? 'block' : 'hidden'}`} />
                  <canvas ref={canvasRef} width={960} height={540} className={`h-full w-full object-cover ${cameraActive ? 'hidden' : 'block'}`} />
                </>
              )}
              {progress.active && <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 animate-pulse bg-gradient-to-r from-transparent via-sky-400 to-transparent shadow-[0_0_16px_rgba(56,189,248,0.9)]" />}
              {selectedObjId && activeObjects.filter((o) => o.object_id === selectedObjId).map((obj) => (
                <div key={obj.object_id} style={{ left: `${obj.bbox[0] * 100}%`, top: `${obj.bbox[1] * 100}%`, width: `${(obj.bbox[2] - obj.bbox[0]) * 100}%`, height: `${(obj.bbox[3] - obj.bbox[1]) * 100}%` }} className="pointer-events-none absolute rounded-lg border-2 border-[#F26419] bg-[#F26419]/15" />
              ))}
            </div>
          </SmartGlasses3DFrame>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-xs font-bold" style={{ color: 'var(--ink-muted)' }}><Eye className="h-3.5 w-3.5" /> Detected Objects:</span>
            {activeObjects.map((o) => {
              const selected = selectedObjId === o.object_id;
              return (
                <button key={o.object_id} type="button" onClick={() => setSelectedObjId((prev) => (prev === o.object_id ? '' : o.object_id))} className="rounded-full border px-2.5 py-0.5 text-[11px] font-bold transition" style={{ backgroundColor: selected ? 'var(--brand-saffron-soft)' : 'var(--brand-blue-soft)', borderColor: selected ? 'var(--brand-saffron)' : 'transparent', color: selected ? 'var(--brand-saffron)' : 'var(--brand-blue)' }}>
                  {o.label.replace(/_/g, ' ')} ({Math.round(o.confidence * 100)}%)
                </button>
              );
            })}
          </div>

          <div data-testid="qvision-contextual-insight" className="rounded-xl border p-3.5 text-xs" style={{ backgroundColor: 'var(--brand-saffron-soft)', borderColor: 'var(--brand-saffron)' }}>
            <div className="mb-1 flex items-center justify-between gap-2 text-[11px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-saffron)' }}>
              <span className="inline-flex items-center gap-1.5"><Sparkles className="h-3.5 w-3.5" /> Contextual Grounding</span>
              <button type="button" onClick={() => void hearSignAloud(groundingText)} className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold" style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--brand-saffron)' }}>
                <Volume2 className="h-3 w-3" /> Read Insight
              </button>
            </div>
            <p className="indic-safe leading-relaxed font-semibold" style={{ color: 'var(--ink-primary)' }}>{groundingText}</p>
          </div>
        </div>

        <div className="flex flex-col gap-3">
          {hasStructuredExtract && analysis ? (
            <DocStructuredExtractCard gpuOnline={backendStatus === 'live'} onRetryGpu={() => void refreshKV(true)} onAutoCropRescan={() => void runScan(uploadedFile ?? undefined, true)} documentType={analysis.resolved_category?.label || analysis.document_type || 'Document'} extractedData={analysis.extracted_data || {}} missingFields={analysis.missing_fields || []} missingDetails={analysis.missing_details} cleanPlainText={analysis.clean_plain_text} droppedGarbageCount={analysis.dropped_garbage_count || 0} lowDpiNote={analysis.low_dpi_note} redacted={redactPii} />
          ) : (
            <div className="space-y-2.5">
              {activeAnchors.map((anc, idx) => {
                const displaySource = isEnglishTarget && !analysis ? (enrich.indicSources[idx] ?? anc.source_text) : anc.source_text;
                const suppressEcho = Boolean(analysis && shouldSuppressDuplicateAnchor({ source_text: displaySource, translated_text: anc.translated_text }, translateEnabled));
                return (
                  <div key={anc.anchor_id} className="rounded-xl border p-3" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
                    <div className="mb-1 flex items-center justify-between gap-2 text-[11px] font-bold">
                      {!suppressEcho ? <span className="indic-safe" style={{ color: 'var(--ink-muted)' }}>{displaySource}</span> : <span />}
                      <button type="button" onClick={() => void hearSignAloud(anc.translated_text)} className="inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold" style={{ backgroundColor: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
                        <Volume2 className="h-3 w-3" /> Hear Aloud
                      </button>
                    </div>
                    <div className="indic-safe text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>{anc.translated_text}</div>
                  </div>
                );
              })}
            </div>
          )}

          <SmartFrameUseCaseActions analysis={analysis} langName={langName} onExplainAloud={(txt) => void hearSignAloud(txt)} />
          {showDevControls && analysis && (
            <div className="font-mono-tabular rounded-xl border p-3 text-[11px]" style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-muted)' }}>
              Engine: {analysis.ocr_engine} · OCR {analysis.stage_ms.ocr_ms} ms · Redacted PII: {analysis.redacted_count} · 0 B Disk
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
