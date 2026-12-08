import React, { useCallback, useContext, useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { Glasses, RotateCcw, Sparkles } from 'lucide-react';
import { PlatformContext } from '../../context/usePlatform';
import {
  SmartGlassesRigSceneRefs,
  applyPaletteToRefs,
  createProceduralGlassesGroup,
  disposeObject3DTree,
  tryLoadGlbIntoRig,
} from './smartGlassesThreeScene';

export interface Pose6Dof {
  yaw: number;
  pitch: number;
  roll: number;
}

export interface SmartGlassesWebGLRigProps {
  enable3D?: boolean;
  theme?: 'light' | 'dark';
  scanning?: boolean;
  glbUrl?: string;
  pose?: Pose6Dof;
  onPoseChange?: (pose: Pose6Dof) => void;
  className?: string;
}

const POSE_AXES: ReadonlyArray<{ key: keyof Pose6Dof; label: string; min: number; max: number; accent: string }> = [
  { key: 'yaw', label: 'Yaw (Left/Right)', min: -35, max: 35, accent: 'accent-[#F26419]' },
  { key: 'pitch', label: 'Pitch (Up/Down)', min: -20, max: 20, accent: 'accent-[#10B981]' },
  { key: 'roll', label: 'Roll (Tilt)', min: -15, max: 15, accent: 'accent-[#2563EB]' },
];

function readReducedMotion(): boolean {
  try {
    return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false;
  } catch {
    return false;
  }
}

export const SmartGlassesWebGLRig: React.FC<SmartGlassesWebGLRigProps> = ({
  enable3D,
  theme,
  scanning = false,
  glbUrl,
  pose: controlledPose,
  onPoseChange,
  className = '',
}) => {
  const platformCtx = useContext(PlatformContext);
  const resolvedTheme: 'light' | 'dark' = theme ?? platformCtx?.theme ?? 'light';
  const resolvedEnable3D = (enable3D ?? platformCtx?.use3D ?? true) && !readReducedMotion();

  const [internalPose, setInternalPose] = useState<Pose6Dof>({ yaw: 0, pitch: 0, roll: 0 });
  const pose = controlledPose ?? internalPose;
  const [autoFloat, setAutoFloat] = useState(true);
  const [webglFailed, setWebglFailed] = useState(false);

  const stageRef = useRef<HTMLDivElement>(null);
  const refsRef = useRef<SmartGlassesRigSceneRefs | null>(null);
  const animStateRef = useRef({ pose, autoFloat, scanning, resolvedTheme });

  useEffect(() => {
    animStateRef.current = { pose, autoFloat, scanning, resolvedTheme };
    if (refsRef.current) applyPaletteToRefs(refsRef.current, resolvedTheme);
  }, [pose, autoFloat, scanning, resolvedTheme]);

  const showLiteFallback = !resolvedEnable3D || webglFailed;

  const commitPose = useCallback(
    (nextPose: Pose6Dof) => {
      setInternalPose(nextPose);
      onPoseChange?.(nextPose);
    },
    [onPoseChange],
  );

  const handleSlider = (axis: keyof Pose6Dof, rawVal: string) => {
    setAutoFloat(false);
    commitPose({ ...pose, [axis]: Math.round(Number(rawVal) || 0) });
  };

  useEffect(() => {
    const host = stageRef.current;
    if (!host || showLiteFallback) return;

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'high-performance' });
    } catch {
      queueMicrotask(() => setWebglFailed(true));
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.domElement.dataset.testid = 'smart-glasses-webgl-canvas';
    Object.assign(renderer.domElement.style, { width: '100%', height: '100%', display: 'block' });
    host.replaceChildren(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(34, 16 / 9, 0.1, 30);
    camera.position.set(0, 0.15, 5.1);

    const keyLight = new THREE.DirectionalLight(0xffffff, 1.35);
    keyLight.position.set(3.2, 4.0, 4.5);
    const rimLight = new THREE.DirectionalLight(0x10b981, 0.85);
    rimLight.position.set(-3.5, -1.5, -2.5);
    scene.add(new THREE.AmbientLight(0xffffff, 0.95), keyLight, rimLight);

    const rigGroup = new THREE.Group();
    const hardwareHolder = new THREE.Group();
    const { hardwareGroup, refs } = createProceduralGlassesGroup(animStateRef.current.resolvedTheme);
    refsRef.current = refs;
    hardwareHolder.add(hardwareGroup);
    rigGroup.add(hardwareHolder);
    scene.add(rigGroup);

    let disposed = false;
    if (glbUrl) void tryLoadGlbIntoRig(glbUrl, hardwareHolder, () => disposed);

    const resize = () => {
      if (!renderer || disposed) return;
      const rect = host.getBoundingClientRect();
      const w = Math.max(260, rect.width || 480);
      const h = Math.max(180, rect.height || 230);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
    };
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    ro?.observe(host);
    window.addEventListener('resize', resize);
    resize();

    let rafId = 0;
    let lost = false;
    const clock = new THREE.Clock();
    const animate = () => {
      if (disposed) return;
      rafId = requestAnimationFrame(animate);
      if (lost || document.hidden || !renderer) return;
      const t = clock.getElapsedTime();
      const cur = animStateRef.current;
      const degToRad = Math.PI / 180;
      rigGroup.rotation.y = cur.pose.yaw * degToRad + (cur.autoFloat ? Math.sin(t * 0.95) * 8 * degToRad : 0);
      rigGroup.rotation.x = cur.pose.pitch * degToRad + (cur.autoFloat ? Math.cos(t * 0.75) * 4 * degToRad : 0);
      rigGroup.rotation.z = cur.pose.roll * degToRad;
      rigGroup.position.y = cur.autoFloat ? Math.sin(t * 1.4) * 0.045 : 0;
      refs.scanBeam.visible = cur.scanning;
      if (cur.scanning) refs.scanBeam.position.y = Math.sin(t * 3.1) * 0.34;
      renderer.render(scene, camera);
    };
    animate();

    const onVisibilityChange = () => {
      if (!document.hidden && !lost && !disposed) renderer?.render(scene, camera);
    };
    const onLost = (e: Event) => {
      e.preventDefault();
      lost = true;
      cancelAnimationFrame(rafId);
      queueMicrotask(() => setWebglFailed(true));
    };
    const onRestored = () => {
      lost = false;
      animate();
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    renderer.domElement.addEventListener('webglcontextlost', onLost, false);
    renderer.domElement.addEventListener('webglcontextrestored', onRestored, false);

    return () => {
      disposed = true;
      refsRef.current = null;
      cancelAnimationFrame(rafId);
      ro?.disconnect();
      window.removeEventListener('resize', resize);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      renderer?.domElement.removeEventListener('webglcontextlost', onLost);
      renderer?.domElement.removeEventListener('webglcontextrestored', onRestored);
      disposeObject3DTree(rigGroup);
      renderer?.dispose();
    };
  }, [showLiteFallback, glbUrl]);

  const poseSummary = 'Yaw ' + pose.yaw + ' deg · Pitch ' + pose.pitch + ' deg · Roll ' + pose.roll + ' deg';

  return (
    <div data-testid="smart-glasses-webgl-rig" className={('rounded-2xl border border-[var(--border-hairline)] p-3.5 sm:p-4 ' + className).trim()} style={{ backgroundColor: 'var(--bg-surface)' }}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-primary)' }}>
            <Glasses className="h-4 w-4 text-[#F26419]" /> Smart AI Frame™ 6-DoF Optics
          </span>
          <span className="font-mono-tabular rounded-full px-2.5 py-0.5 text-[10px] font-bold" style={{ backgroundColor: showLiteFallback ? 'var(--brand-saffron-soft)' : 'var(--brand-emerald-soft)', color: showLiteFallback ? 'var(--brand-saffron)' : 'var(--brand-emerald)' }}>
            {showLiteFallback ? '3D: Lite' : 'WebGL 3D'}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button type="button" onClick={() => setAutoFloat((v) => !v)} aria-pressed={autoFloat} className="inline-flex items-center gap-1 rounded-full border border-[var(--border-strong)] px-2.5 py-1 text-[11px] font-bold" style={{ backgroundColor: autoFloat ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)', color: autoFloat ? 'var(--brand-emerald)' : 'var(--ink-primary)' }}>
            <Sparkles className="h-3 w-3" /> {autoFloat ? 'Auto Float' : 'Manual 6-DoF'}
          </button>
          <button type="button" data-testid="webgl-pose-center-btn" onClick={() => commitPose({ yaw: 0, pitch: 0, roll: 0 })} className="inline-flex items-center gap-1 rounded-full border border-[var(--border-strong)] px-2.5 py-1 text-[11px] font-bold" style={{ backgroundColor: 'var(--bg-subtle)', color: 'var(--ink-primary)' }}>
            <RotateCcw className="h-3 w-3" /> Center
          </button>
        </div>
      </div>

      {showLiteFallback ? (
        <div data-testid="smart-glasses-lite-fallback" className="mb-3 flex min-h-[168px] flex-col items-center justify-center rounded-xl border border-dashed border-[var(--border-strong)] p-4 text-center" style={{ backgroundColor: 'var(--bg-subtle)' }}>
          <Glasses className="mb-2 h-8 w-8 text-[#F26419]" />
          <p className="text-xs font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            3D: Lite Eyewear Preview · {resolvedTheme === 'dark' ? 'Obsidian Carbon' : 'Aerospace Titanium'}
          </p>
          <p className="font-mono-tabular mt-1 text-[11px]" style={{ color: 'var(--ink-secondary)' }}>
            {poseSummary}{scanning ? ' · Optical Scan Active' : ''}
          </p>
        </div>
      ) : (
        <div ref={stageRef} className="mb-3 h-[210px] w-full overflow-hidden rounded-xl border border-[var(--border-hairline)] sm:h-[235px]" style={{ background: resolvedTheme === 'dark' ? 'radial-gradient(circle at 50% 45%, #0f1b36 0%, #060b16 100%)' : 'radial-gradient(circle at 50% 45%, #eef4ff 0%, #dbe6f7 100%)' }} />
      )}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {POSE_AXES.map((axis) => (
          <label key={axis.key} className="flex flex-col gap-1 text-[11px] font-bold" style={{ color: 'var(--ink-secondary)' }}>
            <span className="flex justify-between"><span>{axis.label}</span><span className="font-mono-tabular">{pose[axis.key]} deg</span></span>
            <input type="range" aria-label={axis.label} min={axis.min} max={axis.max} step={1} value={pose[axis.key]} onChange={(e) => handleSlider(axis.key, e.target.value)} className={axis.accent} />
          </label>
        ))}
      </div>
    </div>
  );
};

export default SmartGlassesWebGLRig;
