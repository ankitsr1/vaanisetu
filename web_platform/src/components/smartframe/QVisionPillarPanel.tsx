import React, { useEffect, useRef, useState } from 'react';
import { Camera, CameraOff, Eye, ScanLine, ShieldCheck, Sparkles, Upload, Volume2 } from 'lucide-react';
import { formatLanguageDisplayName, getLanguageMeta } from '../../data/languages';
import {
  SMART_FRAME_SCENARIOS,
  SmartFrameScenarioId,
  SmartFrameScenarioSpec,
  drawScenarioCanvas,
  resolveScenarioAnchorTranslation,
} from '../../data/smartFrameScenarios';
import { SCENARIO_ENRICHMENTS } from '../../data/smartFrameTranslatePresets';
import { SmartFrameAnalysisResponse, SmartFrameAnchor } from '../../lib/apiClient';
import { usePlatform } from '../../context/usePlatform';
import {
  buildSmartFramePreviewResult,
  captureVideoOrCanvasBlob,
  playSmartFrameTts,
} from './smartFrameHudHelpers';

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
  const { api, audio, backendStatus, toast } = usePlatform();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const [cameraActive, setCameraActive] = useState(false);
  const [redactPii, setRedactPii] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [uploadedPreviewUrl, setUploadedPreviewUrl] = useState<string>('');
  const [uploadedFile, setUploadedFile] = useState<File | null>(null);

  const langMeta = getLanguageMeta(targetLang);
  const langName = formatLanguageDisplayName(langMeta);
  const enrich = SCENARIO_ENRICHMENTS[scenario.id];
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

  const previewAnchors: SmartFrameAnchor[] = scenario.anchors.map((a, idx) => ({
    anchor_id: a.anchor_id,
    bbox: a.bbox,
    source_text: isEnglishTarget ? enrich.indicSources[idx] ?? a.source_text : a.source_text,
    translated_text: resolveScenarioAnchorTranslation(a, targetLang, langMeta),
    confidence: 0.96,
    z_depth_m: a.z_depth_m,
  }));

  const runScan = async (overrideFile?: File) => {
    setScanning(true);
    audio.ensureContext();
    try {
      const payloadBlob =
        overrideFile ??
        uploadedFile ??
        (await captureVideoOrCanvasBlob(cameraActive, videoRef.current, canvasRef.current, scenario));
      if (backendStatus === 'live' && payloadBlob) {
        const res = await api.analyzeSmartFrame(payloadBlob, {
          targetLang,
          scenario: scenario.id,
          redactPii,
          speakCue: false,
        });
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

  const activeAnchors = analysis?.ocr_anchors ?? previewAnchors;
  const activeObjects = analysis?.objects ?? scenario.detectedObjects;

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
            <input type="file" accept="image/*" className="hidden" onChange={(e) => {
              const file = e.target.files?.[0];
              e.currentTarget.value = '';
              if (!file) return;
              if (uploadedPreviewUrl) URL.revokeObjectURL(uploadedPreviewUrl);
              setUploadedPreviewUrl(URL.createObjectURL(file));
              setUploadedFile(file);
              setCameraActive(false);
              void runScan(file);
            }} />
          </label>
          <button type="button" onClick={() => setRedactPii((v) => !v)} className="inline-flex items-center gap-1 rounded-full border px-3 py-1.5 text-xs font-bold" style={{ backgroundColor: redactPii ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)', borderColor: redactPii ? 'var(--brand-emerald)' : 'var(--border-hairline)', color: redactPii ? 'var(--brand-emerald)' : 'var(--ink-muted)' }}>
            <ShieldCheck className="h-3.5 w-3.5" /> Privacy: Mask PII
          </button>
          <button type="button" data-testid="qvision-scan-btn" onClick={() => void runScan()} disabled={scanning} className="inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-bold text-white" style={{ backgroundColor: 'var(--brand-saffron)' }}>
            <ScanLine className="h-3.5 w-3.5" /> {scanning ? 'Scanning...' : 'Scan & Translate Scene'}
          </button>
        </div>
      </div>

      <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        {SMART_FRAME_SCENARIOS.map((sc) => {
          const active = sc.id === scenario.id && !uploadedPreviewUrl;
          return (
            <button key={sc.id} type="button" onClick={() => { setUploadedPreviewUrl(''); setUploadedFile(null); onSelectScenario(sc.id); }} className="whitespace-nowrap rounded-xl border px-3 py-1.5 text-center text-xs font-bold" style={{ backgroundColor: active ? 'var(--brand-saffron)' : 'var(--bg-subtle)', borderColor: active ? 'var(--brand-saffron)' : 'var(--border-hairline)', color: active ? '#FFFFFF' : 'var(--ink-secondary)' }}>
              {sc.shortLabel}
            </button>
          );
        })}
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.15fr_0.85fr]">
        <div className="relative aspect-[16/9] overflow-hidden rounded-2xl border bg-[#091122]" style={{ borderColor: 'rgba(56,189,248,0.3)' }}>
          {uploadedPreviewUrl ? (
            <img src={uploadedPreviewUrl} alt="Uploaded scene preview" className="h-full w-full object-contain" />
          ) : (
            <>
              <video ref={videoRef} muted playsInline className={`h-full w-full object-cover ${cameraActive ? 'block' : 'hidden'}`} />
              <canvas ref={canvasRef} width={960} height={540} className={`h-full w-full object-cover ${cameraActive ? 'hidden' : 'block'}`} />
            </>
          )}
        </div>

        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-xs font-bold" style={{ color: 'var(--ink-muted)' }}>
              <Eye className="h-3.5 w-3.5" /> Detected Objects:
            </span>
            {activeObjects.map((o) => (
              <span key={o.object_id} className="rounded-full px-2.5 py-0.5 text-[11px] font-bold" style={{ backgroundColor: 'var(--brand-blue-soft)', color: 'var(--brand-blue)' }}>
                {o.label.replace(/_/g, ' ')} ({Math.round(o.confidence * 100)}%)
              </span>
            ))}
          </div>

          <div className="space-y-2.5">
            {activeAnchors.map((anc, idx) => {
              const displaySource = isEnglishTarget && !analysis ? (enrich.indicSources[idx] ?? anc.source_text) : anc.source_text;
              return (
                <div key={anc.anchor_id} className="rounded-xl border p-3" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
                  <div className="mb-1 flex items-center justify-between gap-2 text-[11px] font-bold">
                    <span className="indic-safe" style={{ color: 'var(--ink-muted)' }}>{displaySource}</span>
                    <button
                      type="button"
                      onClick={() => void hearSignAloud(anc.translated_text)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold"
                      style={{ backgroundColor: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
                    >
                      <Volume2 className="h-3 w-3" /> Hear Aloud
                    </button>
                  </div>
                  <div className="indic-safe text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>{anc.translated_text}</div>
                </div>
              );
            })}
          </div>

          <div
            data-testid="qvision-contextual-insight"
            className="rounded-xl border p-3.5 text-xs"
            style={{ backgroundColor: 'var(--brand-saffron-soft)', borderColor: 'var(--brand-saffron)' }}
          >
            <div className="mb-1 flex items-center justify-between gap-2 text-[11px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-saffron)' }}>
              <span className="inline-flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5" /> Contextual Grounding
              </span>
              <button
                type="button"
                onClick={() => void hearSignAloud(enrich.insight)}
                className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold"
                style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--brand-saffron)' }}
              >
                <Volume2 className="h-3 w-3" /> Read Insight
              </button>
            </div>
            <p className="leading-relaxed font-semibold" style={{ color: 'var(--ink-primary)' }}>
              {enrich.insight}
            </p>
          </div>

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
