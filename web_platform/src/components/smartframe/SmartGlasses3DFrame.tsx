import React, { useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Eye, Glasses, Maximize2, Radio, Sparkles } from 'lucide-react';
import type { SmartFramePillar } from './SmartFramePillarTabs';

export interface SmartGlasses3DFrameProps {
  pillar: SmartFramePillar;
  targetLangLabel: string;
  enable3D: boolean;
  isLiveCamera?: boolean;
  isActiveStream?: boolean;
  statusBadge?: string;
  /** Left-lens or full-visor optical projection content */
  children: React.ReactNode;
  /** Optional binocular right-lens HUD readout (used in Q-Translate / Split Lens mode) */
  rightLensSlot?: React.ReactNode;
  /** Optional footer bar projected at the bottom edge of the frame */
  footerSlot?: React.ReactNode;
}

const PILLAR_OPTICAL_META: Record<SmartFramePillar, { tag: string; hudAccent: string; modeLabel: string }> = {
  'q-translate': { tag: 'Q-TRANSLATE AI™ · BINOCULAR SUBTITLE OPTICS', hudAccent: '#F26419', modeLabel: '22-Lang Audio Waveguide' },
  'q-vision': { tag: 'Q-VISION AI™ · OPTICAL OCR & OBJECT SCANNER', hudAccent: '#0EA5E9', modeLabel: 'Edge Camera Fusion' },
  'q-ar-nexus': { tag: 'Q-AR NEXUS™ · 6-DOF RETINAL HUD PROJECTION', hudAccent: '#10B981', modeLabel: 'Spatial Anchor Sync' },
};

function prefersReducedMotion(): boolean {
  try {
    return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false;
  } catch {
    return false;
  }
}

export const SmartGlasses3DFrame: React.FC<SmartGlasses3DFrameProps> = ({
  pillar, targetLangLabel, enable3D, isLiveCamera = false, isActiveStream = false,
  statusBadge = '0 B Disk · Own Models', children, rightLensSlot, footerSlot,
}) => {
  const stageRef = useRef<HTMLDivElement>(null);
  const [glassesMode, setGlassesMode] = useState(true);
  const [tilt, setTilt] = useState({ rx: 0, ry: 0, glareX: 50, glareY: 22 });

  const meta = PILLAR_OPTICAL_META[pillar];
  const allow3DTilt = enable3D && glassesMode && !prefersReducedMotion();

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!allow3DTilt || !stageRef.current) return;
    const rect = stageRef.current.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / Math.max(1, rect.width) - 0.5;
    const ny = (e.clientY - rect.top) / Math.max(1, rect.height) - 0.5;
    setTilt({
      rx: Number((-ny * 7.5).toFixed(2)),
      ry: Number((nx * 9.5).toFixed(2)),
      glareX: Math.round((nx + 0.5) * 100),
      glareY: Math.round((ny + 0.5) * 100),
    });
  };

  const resetTilt = () => setTilt({ rx: 0, ry: 0, glareX: 50, glareY: 22 });

  return (
    <div data-testid="smart-glasses-3d-frame" className="rounded-3xl border border-[var(--border-hairline)] p-3 sm:p-5" style={{ backgroundColor: 'var(--bg-surface)' }}>
      {/* Optical Status + 1-Tap 3D Glasses / Flat View Switch */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-hairline)] px-3 py-1 font-mono text-[11px] font-bold" style={{ backgroundColor: 'var(--bg-subtle)', color: meta.hudAccent }}>
            <Radio className={`h-3.5 w-3.5 ${isActiveStream ? 'animate-pulse' : ''}`} />
            {meta.tag}
          </span>
          <span className="rounded-full px-2.5 py-1 font-mono text-[11px] font-semibold text-[var(--ink-muted)]" style={{ backgroundColor: 'var(--bg-subtle)' }}>
            {statusBadge}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <span className="hidden text-xs font-semibold text-[var(--ink-muted)] sm:inline">
            Output: <strong className="text-[var(--ink-primary)]">{targetLangLabel}</strong>
          </span>
          <button
            type="button"
            data-testid="toggle-glasses-frame-btn"
            onClick={() => setGlassesMode((v) => !v)}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-[var(--border-hairline)] px-3 py-1.5 text-xs font-bold text-[var(--ink-primary)] transition-[border-color,transform] hover:-translate-y-0.5 hover:border-[#F26419]"
            style={{ backgroundColor: 'var(--bg-subtle)' }}
          >
            {glassesMode ? (<><Maximize2 className="h-3.5 w-3.5 text-[#F26419]" />Flat View</>) : (<><Glasses className="h-3.5 w-3.5 text-[#F26419]" />3D Glasses View</>)}
          </button>
        </div>
      </div>

      {/* 3D Perspective Stage */}
      <div ref={stageRef} onPointerMove={handlePointerMove} onPointerLeave={resetTilt} className="relative mx-auto w-full" style={{ perspective: allow3DTilt ? '1300px' : 'none' }}>
        <div
          className={glassesMode ? 'relative mx-auto transition-transform duration-200 ease-out' : 'relative mx-auto'}
          style={{
            transform: allow3DTilt ? `rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg)` : 'none',
            transformStyle: allow3DTilt ? 'preserve-3d' : 'flat',
          }}
        >
          {glassesMode && (
            <>
              <div aria-hidden="true" className="pointer-events-none absolute top-7 -left-3 hidden h-10 w-5 rounded-l-xl border border-slate-400/50 bg-gradient-to-b from-slate-200 via-slate-300 to-slate-400 shadow-md lg:block dark:border-slate-700 dark:from-slate-800 dark:via-slate-900 dark:to-black" />
              <div aria-hidden="true" className="pointer-events-none absolute top-7 -right-3 hidden h-10 w-5 rounded-r-xl border border-slate-400/50 bg-gradient-to-b from-slate-200 via-slate-300 to-slate-400 shadow-md lg:block dark:border-slate-700 dark:from-slate-800 dark:via-slate-900 dark:to-black" />
            </>
          )}

          {/* Main Eyewear Rim & Optical Housing (Light Titanium / Dark Obsidian) */}
          <div className={glassesMode ? 'relative overflow-hidden rounded-[2rem] border-[3px] border-slate-300/90 bg-gradient-to-b from-slate-100 via-slate-200/95 to-slate-300/90 p-2.5 shadow-[0_24px_60px_-20px_rgba(15,23,42,0.28)] sm:rounded-[2.6rem] sm:p-3.5 dark:border-slate-700/90 dark:from-[#162038] dark:via-[#0d1528] dark:to-[#070b16] dark:shadow-[0_28px_70px_-18px_rgba(0,0,0,0.8)]' : 'relative overflow-hidden rounded-2xl border border-[var(--border-hairline)] p-1'}>
            {glassesMode && (
              <div className="mb-2.5 flex items-center justify-between px-3 text-[10px] font-bold tracking-wider uppercase text-slate-600 dark:text-slate-300">
                <div className="flex items-center gap-2">
                  <span aria-hidden="true" className="inline-flex h-4 w-4 items-center justify-center rounded-full border border-slate-400 bg-slate-900 shadow-inner dark:border-slate-600">
                    <span className={`h-1.5 w-1.5 rounded-full ${isLiveCamera ? 'bg-emerald-400 animate-pulse' : 'bg-sky-400'}`} />
                  </span>
                  <span className="font-mono">QMN SMART AI FRAME™</span>
                </div>
                <div className="hidden items-center gap-1.5 sm:flex">
                  <Sparkles className="h-3 w-3 text-[#F26419]" />
                  <span className="font-mono">{meta.modeLabel}</span>
                </div>
                <div className="flex items-center gap-1.5 font-mono">
                  <Eye className="h-3.5 w-3.5 text-[#F26419]" />
                  <span>{allow3DTilt ? '3D OPTICS' : 'LITE OPTICS'}</span>
                </div>
              </div>
            )}

            {/* Inner Waveguide Optical Visor Lens */}
            <div className={`relative overflow-hidden ${glassesMode ? 'rounded-[1.5rem] border border-slate-400/40 bg-gradient-to-br from-[#0e172a] via-[#13203b] to-[#0a1122] sm:rounded-[2rem] dark:border-sky-400/20 dark:from-[#060b18] dark:via-[#0b152c] dark:to-[#040812]' : 'rounded-xl bg-[#0e172a]'}`}>
              {glassesMode && (
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-0 z-10 transition-opacity duration-300"
                  style={{ background: `radial-gradient(circle at ${tilt.glareX}% ${tilt.glareY}%, rgba(255,255,255,0.16) 0%, rgba(56,189,248,0.06) 28%, transparent 62%)` }}
                />
              )}
              <div aria-hidden="true" className="pointer-events-none absolute top-3 left-3 z-10 h-4 w-4 border-t-2 border-l-2 border-[#F26419]/65" />
              <div aria-hidden="true" className="pointer-events-none absolute top-3 right-3 z-10 h-4 w-4 border-t-2 border-r-2 border-sky-400/65" />
              <div aria-hidden="true" className="pointer-events-none absolute bottom-3 left-3 z-10 h-4 w-4 border-b-2 border-l-2 border-emerald-400/65" />
              <div aria-hidden="true" className="pointer-events-none absolute bottom-3 right-3 z-10 h-4 w-4 border-b-2 border-r-2 border-[#F26419]/65" />
              {isActiveStream && !prefersReducedMotion() && (
                <motion.div
                  aria-hidden="true"
                  data-testid="smart-glasses-scan-beam"
                  initial={{ top: '6%', opacity: 0.35 }}
                  animate={{ top: ['6%', '92%', '6%'], opacity: [0.45, 0.9, 0.45] }}
                  transition={{ duration: 2.2, repeat: Infinity, ease: 'easeInOut' }}
                  className="pointer-events-none absolute inset-x-3 z-30 h-0.5 rounded-full bg-gradient-to-r from-transparent via-sky-300 to-transparent shadow-[0_0_14px_rgba(56,189,248,0.85)]"
                />
              )}

              {rightLensSlot ? (
                <div className="relative z-20 grid grid-cols-1 gap-3 p-4 sm:p-5 md:grid-cols-2">
                  <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4 backdrop-blur-md">{children}</div>
                  <div className="rounded-2xl border border-[#F26419]/35 bg-[#F26419]/[0.07] p-4 backdrop-blur-md">{rightLensSlot}</div>
                </div>
              ) : (
                <div className="relative z-20 p-2 sm:p-3">{children}</div>
              )}

              {footerSlot && (
                <div className="relative z-20 border-t border-white/10 bg-black/35 px-4 py-2.5 backdrop-blur-md">{footerSlot}</div>
              )}
            </div>

            {glassesMode && (
              <div aria-hidden="true" className="mt-2 flex justify-center">
                <div className="h-2 w-16 rounded-t-full border-t-2 border-x-2 border-slate-400/70 bg-[var(--bg-surface)] dark:border-slate-600/80" />
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
