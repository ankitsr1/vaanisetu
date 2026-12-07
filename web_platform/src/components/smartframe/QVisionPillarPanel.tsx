import React, { useEffect, useRef, useState } from 'react';
import { Camera, CameraOff, Eye, ScanLine, ShieldCheck, Sparkles, Upload, Volume2 } from 'lucide-react';
import { formatLanguageDisplayName, getLanguageMeta } from '../../data/languages';
import {
  SmartFrameScenarioId,
  SmartFrameScenarioSpec,
  drawScenarioCanvas,
} from '../../data/smartFrameScenarios';
import { SCENARIO_ENRICHMENTS } from '../../data/smartFrameTranslatePresets';
import { SmartFrameAnalysisResponse } from '../../lib/apiClient';
import { usePlatform } from '../../context/usePlatform';
import {
  buildQVisionPreviewAnchors,
  buildSmartFramePreviewResult,
  captureVideoOrCanvasBlob,
  playSmartFrameTts,
  useLocalizedScenarioCopy,
} from './smartFrameHudHelpers';
import { SmartFrameScenarioStrip } from './SmartFramePillarTabs';
import { SmartGlasses3DFrame } from './SmartGlasses3DFrame';
import { DocProcessingProgressBar, DocProgressStage } from '../doc/DocProcessingProgressBar';
import { DocStructuredExtractCard } from '../doc/DocStructuredExtractCard';

type QVisionAnalysis = SmartFrameAnalysisResponse & Record<string, any>;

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
  const { api, audio, backendStatus, toast, use3D } = usePlatform();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const [cameraActive, setCameraActive] = useState(false);
  const [redactPii, setRedactPii] = useState(false);
  const [translateEnabled, setTranslateEnabled] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [progressStage, setProgressStage] = useState<DocProgressStage>('uploading');
  const [progressPct, setProgressPct] = useState<number>(0);
  const [progressCompleted, setProgressCompleted] = useState(false);
  const [selectedObjId, setSelectedObjId] = useState<string>('');
  const [uploadedPreviewUrl, setUploadedPreviewUrl] = useState<string>('');
  const [uploadedFile, setUploadedFile] = useState<File | null>(null);
  const qAnalysis = analysis as QVisionAnalysis | null;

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
      streamRef.current?.getTracks().forEach((t) => t.stop());
      if (uploadedPreviewUrl) URL.revokeObjectURL(uploadedPreviewUrl);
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

  const runScan = async (overrideFile?: File) => {
    setScanning(true);
    audio.ensureContext();
    try {
      const payloadBlob = overrideFile ?? uploadedFile ?? (await captureVideoOrCanvasBlob(cameraActive, videoRef.current, canvasRef.current, scenario));
      if (backendStatus === 'live' && payloadBlob) {
        const res = await api.analyzeSmartFrame(payloadBlob, { targetLang, scenario: scenario.id, redactPii, speakCue: false });
        onAnalysisResult(res);
        res.ar_cog_sync_log?.forEach((l) => onPushSyncLog(l.tag, l.msg));
        toast(`Scanned ${res.ocr_anchors.length} signs in ${res.stage_ms.total_ms} ms`);
        setScanning(false);
        return;
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : 'Used interactive preview');
    }
    const preview = buildSmartFramePreviewResult(scenario, targetLang, langMeta, previewAnchors);
    onAnalysisResult(preview.result);
    preview.logs.forEach((l) => onPushSyncLog(l.tag, l.msg));
    setScanning(false);
  };

  const hearSignAloud = async (textToSpeak: string) => {
    await playSmartFrameTts({ text: textToSpeak, targetLang, langName, backendStatus, api, audio, toast });
  };

  const handleUploadChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.currentTarget.value = '';
    if (!file) return;
    if (uploadedPreviewUrl) URL.revokeObjectURL(uploadedPreviewUrl);
    setUploadedPreviewUrl(URL.createObjectURL(file));
    setUploadedFile(file);
    setCameraActive(false);
    void runScan(file);
  };

  const activeAnchors = qAnalysis?.text_anchors ?? qAnalysis?.ocr_anchors ?? previewAnchors;
  const activeObjects = qAnalysis?.detected_objects ?? qAnalysis?.objects ?? scenario.detectedObjects;
  const previewSrc = qAnalysis?.cropped_preview_b64 || uploadedPreviewUrl;
  const groundingText = qAnalysis?.contextual_grounding?.safety_summary || localizedInsight;

  return (
    <div data-testid="qvision-pillar-panel" className="vs-card p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            Q-Vision AI™ — Camera, Photo &amp; Signage Scanner
          </h3>
          <p className="mt-1 text-xs" style={{ color: 'var(--ink-muted)' }}>
            1. Pick camera, photo, or scene → 2. Tap Scan &amp; Translate → 3. Click any sign to hear it in {langName}.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => void toggleCamera()} className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}>
            {cameraActive ? <CameraOff className="h-3.5 w-3.5 text-rose-500" /> : <Camera className="h-3.5 w-3.5" />}
            {cameraActive ? 'Pause Camera' : 'Enable Camera'}
          </button>
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}>
            <Upload className="h-3.5 w-3.5" /> Upload Photo
            <input type="file" accept="image/*" className="hidden" onChange={handleUploadChange} />
          </label>
          <button type="button" data-testid="qvision-pii-toggle" onClick={() => setRedactPii((v) => !v)} className="inline-flex items-center gap-1 rounded-full border px-3 py-1.5 text-xs font-bold" style={{ backgroundColor: redactPii ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)', borderColor: redactPii ? 'var(--brand-emerald)' : 'var(--border-hairline)', color: redactPii ? 'var(--brand-emerald)' : 'var(--ink-muted)' }}>
            <ShieldCheck className="h-3.5 w-3.5" /> Mask PII: {redactPii ? 'ON' : 'OFF'}
          </button>
          <button type="button" data-testid="qvision-translate-toggle" onClick={() => setTranslateEnabled((v) => !v)} className="inline-flex items-center gap-1 rounded-full border px-3 py-1.5 text-xs font-bold" style={{ backgroundColor: translateEnabled ? 'var(--brand-blue-soft)' : 'var(--bg-subtle)', borderColor: translateEnabled ? 'var(--brand-blue)' : 'var(--border-hairline)', color: translateEnabled ? 'var(--brand-blue)' : 'var(--ink-muted)' }}>
            Translate: {translateEnabled ? `ON (${langName})` : 'OFF (English)'}
          </button>
          <button type="button" data-testid="qvision-scan-btn" onClick={() => void runScan()} disabled={scanning} className="inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-bold text-white" style={{ backgroundColor: 'var(--brand-saffron)' }}>
            <ScanLine className="h-3.5 w-3.5" /> {scanning ? 'Scanning...' : 'Scan & Translate Scene'}
          </button>
        </div>
      </div>

      <SmartFrameScenarioStrip
        activeId={scenario.id}
        inactive={Boolean(uploadedPreviewUrl)}
        onSelect={(id) => {
          setUploadedPreviewUrl('');
          setUploadedFile(null);
          onSelectScenario(id);
        }}
      />

      {(scanning || progressCompleted) && (
        <div className="mb-4">
          <DocProcessingProgressBar
            active={scanning}
            completed={progressCompleted}
            fileName={uploadedFile?.name || 'scene.jpg'}
            stage={progressStage}
            serverPercent={progressPct}
            onDismiss={() => setProgressCompleted(false)}
          />
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[1.2fr_0.8fr]">
        <SmartGlasses3DFrame
          pillar="q-vision"
          targetLangLabel={langName}
          enable3D={use3D}
          isLiveCamera={cameraActive}
          isActiveStream={scanning}
          statusBadge={qAnalysis ? `${qAnalysis.ocr_engine ?? 'unified_doc_ai'} · ${Math.round(qAnalysis.stage_ms?.total_ms ?? 0)} ms` : '0 AGPL · RAM-Only'}
        >
          <div className="relative aspect-[16/9] overflow-hidden rounded-xl bg-[#091122]">
            {previewSrc ? (
              <img src={previewSrc} alt="Uploaded scene preview" className="h-full w-full object-contain" />
            ) : (
              <>
                <video ref={videoRef} muted playsInline className={`h-full w-full object-cover ${cameraActive ? 'block' : 'hidden'}`} />
                <canvas ref={canvasRef} width={960} height={540} className={`h-full w-full object-cover ${cameraActive ? 'hidden' : 'block'}`} />
              </>
            )}
            {scanning && (
              <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 animate-pulse bg-gradient-to-r from-transparent via-sky-400 to-transparent shadow-[0_0_16px_rgba(56,189,248,0.9)]" />
            )}
            {selectedObjId && activeObjects.filter((o) => o.object_id === selectedObjId).map((obj) => (
              <div key={obj.object_id} style={{ left: `${obj.bbox[0] * 100}%`, top: `${obj.bbox[1] * 100}%`, width: `${(obj.bbox[2] - obj.bbox[0]) * 100}%`, height: `${(obj.bbox[3] - obj.bbox[1]) * 100}%` }} className="pointer-events-none absolute rounded-lg border-2 border-[#F26419] bg-[#F26419]/15" />
            ))}
          </div>
        </SmartGlasses3DFrame>

        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-xs font-bold" style={{ color: 'var(--ink-muted)' }}>
              <Eye className="h-3.5 w-3.5" /> Detected Objects:
            </span>
            {activeObjects.map((o) => {
              const selected = selectedObjId === o.object_id;
              return (
                <button key={o.object_id} type="button" onClick={() => setSelectedObjId((prev) => (prev === o.object_id ? '' : o.object_id))} className="rounded-full border px-2.5 py-0.5 text-[11px] font-bold transition" style={{ backgroundColor: selected ? 'var(--brand-saffron-soft)' : 'var(--brand-blue-soft)', borderColor: selected ? 'var(--brand-saffron)' : 'transparent', color: selected ? 'var(--brand-saffron)' : 'var(--brand-blue)' }}>
                  {o.label.replace(/_/g, ' ')} ({Math.round(o.confidence * 100)}%)
                </button>
              );
            })}
          </div>

          <div className="space-y-2.5">
            {activeAnchors.map((anc, idx) => {
              const displaySource = isEnglishTarget && !analysis ? (enrich.indicSources[idx] ?? anc.source_text) : anc.source_text;
              return (
                <div key={anc.anchor_id} className="rounded-xl border p-3" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
                  <div className="mb-1 flex items-center justify-between gap-2 text-[11px] font-bold">
                    <span className="indic-safe" style={{ color: 'var(--ink-muted)' }}>{displaySource}</span>
                    <button type="button" onClick={() => void hearSignAloud(anc.translated_text)} className="inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold" style={{ backgroundColor: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
                      <Volume2 className="h-3 w-3" /> Hear Aloud
                    </button>
                  </div>
                  <div className="indic-safe text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>{anc.translated_text}</div>
                </div>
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

          {qAnalysis?.extracted_data && (
            <DocStructuredExtractCard
              gpuOnline={backendStatus === 'live'}
              onRetryGpu={() => void runScan()}
              documentType={qAnalysis.document_type || 'document'}
              extractedData={qAnalysis.extracted_data}
              missingFields={qAnalysis.missing_fields || []}
              cleanPlainText={qAnalysis.clean_plain_text}
              droppedGarbageCount={qAnalysis.dropped_garbage_count || 0}
              lowDpiNote={qAnalysis.low_dpi_note}
              redacted={redactPii}
            />
          )}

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
