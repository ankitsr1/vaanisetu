import React, { useState } from 'react';
import { Camera, CameraOff, Eye, Layers, Mic, Radio, ScanLine, ShieldCheck, Sparkles } from 'lucide-react';
import { SMART_FRAME_SCENARIOS, SmartFrameScenarioSpec } from '../../data/smartFrameScenarios';
import { SmartFrameAnalysisResponse, SmartFrameAnchor } from '../../lib/apiClient';
import { useSmartFrameHudController } from './useSmartFrameHudController';

interface ArHudViewportProps {
  scenario: SmartFrameScenarioSpec;
  onSelectScenario: (id: SmartFrameScenarioSpec['id']) => void;
  targetLang: string;
  bridgeRoomCode: string;
  analysis: SmartFrameAnalysisResponse | null;
  analyzing: boolean;
  onAnalysisResult: (res: SmartFrameAnalysisResponse) => void;
  onPushSyncLog: (tag: string, msg: string) => void;
}

export const ArHudViewport: React.FC<ArHudViewportProps> = ({
  scenario,
  onSelectScenario,
  targetLang,
  bridgeRoomCode,
  analysis,
  analyzing,
  onAnalysisResult,
  onPushSyncLog,
}) => {
  const [layers, setLayers] = useState({
    subtitles: true,
    signage: true,
    objects: true,
    cues: true,
    piiMask: true,
  });

  const {
    videoRef,
    canvasRef,
    cameraActive,
    wsConnected,
    localScanning,
    liveSubtitle,
    langMeta,
    toggleCamera,
    toggleHudSocket,
    handleScanFrame,
    triggerSubtitleTurn,
  } = useSmartFrameHudController({
    scenario,
    targetLang,
    bridgeRoomCode,
    piiMask: layers.piiMask,
    onAnalysisResult,
    onPushSyncLog,
  });

  const activeAnchors: SmartFrameAnchor[] =
    analysis?.ocr_anchors ??
    scenario.anchors.map((a) => ({
      anchor_id: a.anchor_id,
      bbox: a.bbox,
      source_text: a.source_text,
      translated_text: a.translations[targetLang] ?? a.translations.hi ?? a.source_text,
      confidence: 0.96,
      z_depth_m: a.z_depth_m,
    }));
  const activeObjects = analysis?.objects ?? scenario.detectedObjects;
  const activeCues = analysis?.spatial_cues ?? [
    {
      cue_id: 'default',
      severity: scenario.id === 'industrial' ? 'warning' : 'ok',
      title: scenario.badge,
      detail: activeAnchors[0]?.translated_text ?? scenario.subtitle,
    },
  ];

  return (
    <div className="rounded-3xl border border-slate-700/70 bg-[#050814] p-4 text-slate-100 shadow-2xl sm:p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2 text-xs font-bold">
          <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-emerald-400" />
          <span className="font-mono-tabular tracking-wider text-emerald-400">NEURAL LINK: ACTIVE</span>
          <span className="font-mono-tabular hidden rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300 sm:inline">
            SECURE_VOX_V2 · 0 B DISK
          </span>
          {bridgeRoomCode && (
            <span className="font-mono-tabular rounded bg-cyan-500/20 px-2 py-0.5 text-[11px] text-cyan-300">
              BRIDGE {bridgeRoomCode}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void toggleCamera()}
            data-testid="smart-frame-camera-btn"
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-bold text-slate-200 transition hover:border-cyan-400"
          >
            {cameraActive ? <CameraOff className="h-3.5 w-3.5 text-rose-400" /> : <Camera className="h-3.5 w-3.5 text-cyan-400" />}
            {cameraActive ? 'Pause Camera' : 'Enable Live Camera'}
          </button>
          <button
            type="button"
            onClick={toggleHudSocket}
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-bold text-slate-200 transition hover:border-emerald-400"
          >
            <Radio className={`h-3.5 w-3.5 ${wsConnected ? 'text-emerald-400' : 'text-slate-400'}`} />
            {wsConnected ? 'WS HUD Connected' : 'Connect WS HUD'}
          </button>
          <button
            type="button"
            onClick={() => void handleScanFrame()}
            disabled={analyzing || localScanning}
            data-testid="smart-frame-scan-btn"
            className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-bold text-white transition"
            style={{ background: 'var(--brand-saffron)' }}
          >
            <ScanLine className="h-3.5 w-3.5" />
            {analyzing || localScanning ? 'Fusing Frame...' : 'Analyze Frame (RAM)'}
          </button>
        </div>
      </div>

      <div className="mb-3 flex flex-wrap gap-1.5">
        {SMART_FRAME_SCENARIOS.map((sc) => (
          <button
            key={sc.id}
            type="button"
            onClick={() => onSelectScenario(sc.id)}
            className={`rounded-full px-3 py-1 text-xs font-bold transition ${
              sc.id === scenario.id
                ? 'bg-amber-500 text-slate-950'
                : 'border border-slate-700 bg-slate-900/90 text-slate-300 hover:border-amber-400'
            }`}
          >
            {sc.shortLabel}
          </button>
        ))}
      </div>

      <div className="relative aspect-[16/9] w-full overflow-hidden rounded-2xl border border-cyan-500/35 bg-[#040712]">
        <video ref={videoRef} muted playsInline className={`h-full w-full object-cover ${cameraActive ? 'block' : 'hidden'}`} />
        <canvas ref={canvasRef} width={960} height={540} className={`h-full w-full object-cover ${cameraActive ? 'hidden' : 'block'}`} />

        <div className="pointer-events-none absolute inset-3">
          <div className="absolute left-0 top-0 h-5 w-5 border-l-2 border-t-2 border-cyan-400/80" />
          <div className="absolute right-0 top-0 h-5 w-5 border-r-2 border-t-2 border-cyan-400/80" />
          <div className="absolute bottom-0 left-0 h-5 w-5 border-b-2 border-l-2 border-cyan-400/80" />
          <div className="absolute bottom-0 right-0 h-5 w-5 border-b-2 border-r-2 border-cyan-400/80" />
        </div>

        {layers.objects &&
          activeObjects.map((obj) => (
            <div
              key={obj.object_id}
              style={{
                left: `${obj.bbox[0] * 100}%`,
                top: `${obj.bbox[1] * 100}%`,
                width: `${(obj.bbox[2] - obj.bbox[0]) * 100}%`,
                height: `${(obj.bbox[3] - obj.bbox[1]) * 100}%`,
              }}
              className="pointer-events-none absolute rounded-lg border border-dashed border-cyan-400/65 bg-cyan-500/5"
            >
              <span className="font-mono-tabular inline-block rounded-br bg-cyan-950/90 px-1.5 py-0.5 text-[10px] font-bold text-cyan-300">
                {obj.label} · {Math.round(obj.confidence * 100)}%
              </span>
            </div>
          ))}

        {layers.signage &&
          activeAnchors.map((anc) => (
            <div
              key={anc.anchor_id}
              style={{
                left: `${anc.bbox[0] * 100}%`,
                top: `${anc.bbox[1] * 100}%`,
                width: `${(anc.bbox[2] - anc.bbox[0]) * 100}%`,
                minHeight: `${(anc.bbox[3] - anc.bbox[1]) * 100}%`,
              }}
              className="pointer-events-none absolute flex flex-col justify-between rounded-lg border-2 border-amber-400/90 bg-slate-950/85 px-2.5 py-1.5 shadow-lg backdrop-blur-sm"
            >
              <div className="flex items-center justify-between gap-2 text-[10px] font-bold text-amber-300">
                <span className="font-mono-tabular">
                  {anc.anchor_id} · {anc.z_depth_m}m
                </span>
                <span className="font-mono-tabular">{langMeta.name}</span>
              </div>
              <div className="indic-safe text-xs font-extrabold text-white sm:text-sm">{anc.translated_text}</div>
            </div>
          ))}

        {layers.cues && activeCues[0] && (
          <div className="pointer-events-none absolute right-4 top-4 max-w-[260px] rounded-xl border border-amber-400/50 bg-slate-950/88 px-3 py-2 text-[11px] backdrop-blur-md">
            <div className="flex items-center gap-1 font-bold text-amber-300">
              <Sparkles className="h-3 w-3 shrink-0" /> {activeCues[0].title}
            </div>
            <div className="mt-0.5 line-clamp-2 text-slate-300">{activeCues[0].detail}</div>
          </div>
        )}

        {layers.subtitles && (
          <div className="absolute inset-x-4 bottom-3 rounded-2xl border border-slate-700/80 bg-slate-950/90 px-4 py-2.5 backdrop-blur-md">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-bold text-emerald-400">
              <span className="font-mono-tabular">
                Q-TRANSLATE AI™ LIVE SUBTITLES · {langMeta.name.toUpperCase()} ({langMeta.nativeName})
              </span>
              <button
                type="button"
                onClick={triggerSubtitleTurn}
                className="inline-flex items-center gap-1 rounded bg-emerald-500/20 px-2 py-0.5 text-emerald-300 hover:bg-emerald-500/30"
              >
                <Mic className="h-3 w-3" /> Push Subtitle Turn
              </button>
            </div>
            <p className="mt-1 text-xs text-slate-400">{liveSubtitle.src}</p>
            <p className="indic-safe text-sm font-extrabold text-white">{liveSubtitle.tx}</p>
          </div>
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1 font-bold text-slate-400">
            <Layers className="h-3.5 w-3.5" /> HUD Layers:
          </span>
          {(
            [
              ['subtitles', 'Subtitles'],
              ['signage', 'Signage Translation'],
              ['objects', 'Object Anchors'],
              ['cues', 'Spatial Cues'],
              ['piiMask', 'DPDP PII Mask'],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setLayers((prev) => ({ ...prev, [key]: !prev[key] }))}
              className={`rounded-lg px-2.5 py-1 text-[11px] font-bold transition ${
                layers[key] ? 'bg-cyan-500/20 text-cyan-300' : 'bg-slate-900 text-slate-500'
              }`}
            >
              {layers[key] ? '✓ ' : ''}
              {label}
            </button>
          ))}
        </div>
        <span className="font-mono-tabular inline-flex items-center gap-1 text-[11px] text-emerald-400">
          <ShieldCheck className="h-3.5 w-3.5" /> <Eye className="h-3.5 w-3.5" /> RAM-Only 0 B Disk
        </span>
      </div>
    </div>
  );
};
