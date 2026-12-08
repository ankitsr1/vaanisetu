import React, { useState } from 'react';
import { Camera, CameraOff, Eye, Layers, Mic, Radio, ScanLine, ShieldCheck, Sparkles } from 'lucide-react';
import { formatLanguageBadge, formatLanguageDisplayName } from '../../data/languages';
import { SmartFrameScenarioSpec } from '../../data/smartFrameScenarios';
import { SmartFrameAnalysisResponse, SmartFrameAnchor } from '../../lib/apiClient';
import { usePlatform } from '../../context/usePlatform';
import { SmartFrameScenarioStrip } from './SmartFramePillarTabs';
import { SmartGlasses3DFrame } from './SmartGlasses3DFrame';
import { Hardware6DofSimulatorSection } from './Hardware6DofSimulatorSection';
import { Pose6Dof } from './SmartGlassesWebGLRig';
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
  showDevControls?: boolean;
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
  showDevControls = false,
}) => {
  const { use3D, theme } = usePlatform();
  const [pose, setPose] = useState<Pose6Dof>({ yaw: 0, pitch: 0, roll: 0 });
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
    previewAnchors,
    langMeta,
    toggleCamera,
    toggleHudSocket,
    handleScanFrame,
    triggerSubtitleTurn,
    sendPose6Dof,
  } = useSmartFrameHudController({
    scenario,
    targetLang,
    bridgeRoomCode,
    piiMask: layers.piiMask,
    onAnalysisResult,
    onPushSyncLog,
  });

  const activeAnchors: SmartFrameAnchor[] = analysis?.ocr_anchors ?? previewAnchors;
  const activeObjects = analysis?.objects ?? scenario.detectedObjects;
  const activeCue = analysis?.spatial_cues?.[0] ?? {
    cue_id: 'default',
    severity: scenario.id === 'industrial' ? 'warning' : 'ok',
    title: scenario.badge,
    detail: activeAnchors[0]?.translated_text ?? scenario.subtitle,
  };
  const topDetObj = activeObjects[0];
  const langShortLabel = formatLanguageDisplayName(langMeta);
  const langUpperBadge = formatLanguageBadge(langMeta);

  return (
    <div className="vs-card p-4 sm:p-5">
      {/* Cohesive Dual-Theme Telemetry Toolbar */}
      <div
        className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b pb-3"
        style={{ borderColor: 'var(--border-hairline)' }}
      >
        <div className="flex flex-wrap items-center gap-2 text-xs font-bold">
          <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-emerald-500" />
          <span className="font-mono-tabular tracking-wider" style={{ color: 'var(--brand-emerald)' }}>
            {showDevControls ? 'NEURAL LINK: ACTIVE' : 'SMART AR VIEW'}
          </span>
          {showDevControls && (
            <span
              className="font-mono-tabular hidden rounded-md px-2 py-0.5 text-[11px] sm:inline"
              style={{ backgroundColor: 'var(--bg-subtle)', color: 'var(--ink-secondary)' }}
            >
              SECURE_VOX_V2 · 0 B DISK
            </span>
          )}
          {bridgeRoomCode && (
            <span
              className="font-mono-tabular rounded-md px-2 py-0.5 text-[11px]"
              style={{ backgroundColor: 'var(--brand-blue-soft)', color: 'var(--brand-blue)' }}
            >
              BRIDGE {bridgeRoomCode}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => void toggleCamera()} data-testid="smart-frame-camera-btn" className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold transition-[transform,border-color,box-shadow,opacity] hover:opacity-90" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}>
            {cameraActive ? <CameraOff className="h-3.5 w-3.5 text-rose-500" /> : <Camera className="h-3.5 w-3.5" style={{ color: 'var(--brand-blue)' }} />}
            {cameraActive ? 'Pause Camera' : 'Enable Camera'}
          </button>
          {showDevControls && (
            <button type="button" onClick={toggleHudSocket} className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold transition-[transform,border-color,box-shadow,opacity] hover:opacity-90" style={{ backgroundColor: wsConnected ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)', borderColor: wsConnected ? 'var(--brand-emerald)' : 'var(--border-strong)', color: wsConnected ? 'var(--brand-emerald)' : 'var(--ink-primary)' }}>
              <Radio className="h-3.5 w-3.5" style={{ color: wsConnected ? 'var(--brand-emerald)' : 'var(--ink-muted)' }} />
              {wsConnected ? 'WS HUD Connected' : 'Connect WS HUD'}
            </button>
          )}
          <button type="button" onClick={() => void handleScanFrame()} disabled={analyzing || localScanning} data-testid="smart-frame-scan-btn" className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-bold text-white transition-[transform,box-shadow,opacity] hover:opacity-95" style={{ backgroundColor: 'var(--brand-saffron)' }}>
            <ScanLine className="h-3.5 w-3.5" />
            {analyzing || localScanning ? 'Scanning View...' : "Scan What's In View"}
          </button>
        </div>
      </div>

      <SmartFrameScenarioStrip activeId={scenario.id} compact onSelect={onSelectScenario} />

      {/* 3D Smart AI Eyeglasses Projection for Q-AR Nexus™ */}
      <SmartGlasses3DFrame
        pillar="q-ar-nexus"
        targetLangLabel={langShortLabel}
        enable3D={use3D}
        isLiveCamera={cameraActive}
        isActiveStream={wsConnected || localScanning}
        statusBadge={showDevControls ? 'SECURE_VOX_V2 · 60 FPS' : '6-DoF Retinal HUD · 0 B Disk'}
        footerSlot={
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            {showDevControls ? (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="inline-flex items-center gap-1 font-bold text-slate-300">
                  <Layers className="h-3.5 w-3.5" /> HUD Layers:
                </span>
                {([['subtitles', 'Subtitles'], ['signage', 'Signage Translation'], ['objects', 'Object Anchors'], ['cues', 'Spatial Cues'], ['piiMask', 'DPDP PII Mask']] as const).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setLayers((prev) => ({ ...prev, [key]: !prev[key] }))}
                    className={`rounded-lg border px-2.5 py-1 text-[11px] font-bold ${
                      layers[key]
                        ? 'border-sky-400/50 bg-sky-500/20 text-sky-200'
                        : 'border-white/15 bg-white/5 text-slate-400'
                    }`}
                  >
                    {layers[key] ? '✓ ' : ''}{label}
                  </button>
                ))}
              </div>
            ) : (
              <span className="text-[11px] font-semibold text-slate-300">
                All overlays active (subtitles, signage, spatial alerts, PII privacy shield)
              </span>
            )}
            <span className="font-mono-tabular inline-flex items-center gap-1 text-[11px] font-bold text-emerald-400">
              <ShieldCheck className="h-3.5 w-3.5" /> <Eye className="h-3.5 w-3.5" /> RAM-Only 0 B Disk
            </span>
          </div>
        }
      >
        <div
          data-testid="ar-optical-viewfinder"
          className="relative aspect-[16/9] max-h-[440px] w-full overflow-hidden rounded-xl bg-[#091122]"
        >
          <video ref={videoRef} muted playsInline className={`h-full w-full object-cover ${cameraActive ? 'block' : 'hidden'}`} />
          <canvas ref={canvasRef} width={960} height={540} className={`h-full w-full object-cover ${cameraActive ? 'hidden' : 'block'}`} />

        {/* Dedicated Top HUD + Optical Reticle Parallax Layer */}
        <div
          data-testid="ar-hud-reticle-parallax"
          className="pointer-events-none absolute inset-0 transition-transform duration-150 ease-out"
          style={{
            transform: 'translate3d(' + (-pose.yaw * 0.45).toFixed(2) + 'px, ' + (pose.pitch * 0.45).toFixed(2) + 'px, 0) rotate(' + (pose.roll * 0.15).toFixed(2) + 'deg)',
          }}
        >
        <div className="pointer-events-none absolute inset-x-4 top-3 flex items-center justify-between gap-2">
          {layers.objects && topDetObj ? (
            <span className="font-mono-tabular inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/50 bg-slate-950/85 px-2.5 py-1 text-[10px] font-bold text-cyan-300 backdrop-blur-sm">
              {topDetObj.label.replace(/_/g, ' ')} · {Math.round(topDetObj.confidence * 100)}%
            </span>
          ) : (
            <span />
          )}
          {layers.cues && (
            <span
              className="inline-flex max-w-[260px] items-center gap-1 truncate rounded-lg border border-amber-400/50 bg-slate-950/85 px-2.5 py-1 text-[10px] font-bold text-amber-300 backdrop-blur-sm"
              title={activeCue.detail}
            >
              <Sparkles className="h-3 w-3 shrink-0" /> {activeCue.title}
            </span>
          )}
        </div>

        {layers.objects &&
          activeObjects.map((obj) => (
            <div
              key={obj.object_id}
              style={{
                left: `${obj.bbox[0] * 100}%`,
                top: `${Math.max(0.14, obj.bbox[1]) * 100}%`,
                width: `${(obj.bbox[2] - obj.bbox[0]) * 100}%`,
                height: `${(obj.bbox[3] - Math.max(0.14, obj.bbox[1])) * 100}%`,
              }}
              className="pointer-events-none absolute rounded-lg border border-dashed border-cyan-400/55 bg-cyan-500/5"
            />
          ))}

        {layers.signage &&
          activeAnchors.map((anc) => (
            <div
              key={anc.anchor_id}
              style={{
                left: `${anc.bbox[0] * 100}%`,
                top: `${Math.max(0.2, anc.bbox[1]) * 100}%`,
                width: `${(anc.bbox[2] - anc.bbox[0]) * 100}%`,
                minHeight: `${(anc.bbox[3] - anc.bbox[1]) * 100}%`,
              }}
              className="pointer-events-none absolute flex flex-col justify-between rounded-xl border border-amber-400/80 bg-slate-900/82 px-3 py-1.5 shadow-lg backdrop-blur-md"
            >
              <div className="flex items-center justify-between gap-2 text-[10px] font-bold text-amber-300">
                <span className="font-mono-tabular">
                  {anc.anchor_id} · {anc.z_depth_m}m
                </span>
                <span className="font-mono-tabular">{langShortLabel}</span>
              </div>
              <div className="indic-safe text-xs font-bold text-slate-50 sm:text-sm">{anc.translated_text}</div>
            </div>
          ))}
        </div>

        {layers.subtitles && (
          <div className="absolute inset-x-3.5 bottom-3 rounded-xl border border-slate-700/80 bg-slate-950/90 px-3.5 py-2 backdrop-blur-md">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-bold text-emerald-400">
              <span className="font-mono-tabular">
                Q-TRANSLATE AI™ LIVE SUBTITLES · {langUpperBadge}
              </span>
              <button
                type="button"
                onClick={triggerSubtitleTurn}
                className="inline-flex items-center gap-1 rounded bg-emerald-500/20 px-2 py-0.5 text-emerald-300 hover:bg-emerald-500/30"
              >
                <Mic className="h-3 w-3" /> Test Live Subtitle
              </button>
            </div>
            <p className="mt-0.5 text-xs text-slate-300">
              <span className="mr-1.5 font-semibold text-cyan-300">{liveSubtitle.srcTag}:</span>
              {liveSubtitle.src}
            </p>
            <p className="indic-safe text-xs font-extrabold text-white sm:text-sm">{liveSubtitle.tx}</p>
          </div>
        )}
        </div>
      </SmartGlasses3DFrame>

      <Hardware6DofSimulatorSection enable3D={use3D} theme={theme} scanning={wsConnected || localScanning} pose={pose} onPoseChange={(next) => { setPose(next); sendPose6Dof(next); }} />
    </div>
  );
};
