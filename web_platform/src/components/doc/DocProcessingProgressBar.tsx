import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Cpu,
  Crop,
  FileSearch,
  Loader2,
  Sparkles,
  UploadCloud,
  X,
} from 'lucide-react';

export type DocProgressStage =
  | 'uploading'
  | 'enhancing'
  | 'ocr'
  | 'vlm_verify'
  | 'finalizing';

export interface DocProcessingProgressBarProps {
  active: boolean;
  runKey?: number | string;
  fileName?: string;
  stage: DocProgressStage;
  statusMessage?: string;
  serverPercent?: number | null;
  onCancel?: () => void;
}

const STAGES: Array<{
  id: DocProgressStage;
  label: string;
  targetPct: number;
  Icon: React.FC<{ className?: string }>;
}> = [
  { id: 'uploading', label: 'Upload & Validate', targetPct: 16, Icon: UploadCloud },
  { id: 'enhancing', label: 'Auto-Crop & DPI Enhance', targetPct: 38, Icon: Crop },
  { id: 'ocr', label: 'GPU OCR & Anchors', targetPct: 64, Icon: FileSearch },
  { id: 'vlm_verify', label: 'VLM Smart Verify', targetPct: 88, Icon: Cpu },
  { id: 'finalizing', label: 'Clean Output Ready', targetPct: 98, Icon: Sparkles },
];

export const DocProcessingProgressBar: React.FC<DocProcessingProgressBarProps> = ({
  active,
  runKey = 0,
  fileName,
  stage,
  statusMessage,
  serverPercent = null,
  onCancel,
}) => {
  const [tick, setTick] = useState<{
    runKey: number | string;
    elapsedMs: number;
    smoothPct: number;
  }>({
    runKey,
    elapsedMs: 0,
    smoothPct: 12,
  });

  const stageIndex = Math.max(
    0,
    STAGES.findIndex((s) => s.id === stage),
  );
  const stageFloor = STAGES[stageIndex]?.targetPct ?? 16;

  useEffect(() => {
    if (!active) return;
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      setTick((prev) => {
        const basePct = prev.runKey === runKey ? prev.smoothPct : 12;
        const cap =
          serverPercent !== null
            ? Math.max(stageFloor, serverPercent)
            : Math.min(96, stageFloor + 12);
        let nextPct = basePct;
        if (basePct < stageFloor) {
          nextPct = Math.min(stageFloor, basePct + 6);
        } else if (basePct < cap) {
          nextPct = Math.min(cap, basePct + 1.2);
        }
        return {
          runKey,
          elapsedMs: Date.now() - startedAt,
          smoothPct: nextPct,
        };
      });
    }, 140);
    return () => window.clearInterval(timer);
  }, [active, runKey, stageFloor, serverPercent]);

  if (!active) return null;

  const activeElapsedMs = tick.runKey === runKey ? tick.elapsedMs : 0;
  const activeSmooth = tick.runKey === runKey ? Math.max(stageFloor, tick.smoothPct) : stageFloor;
  const displayPct = Math.min(99, Math.max(6, Math.round(serverPercent ?? activeSmooth)));

  return (
    <div
      role="progressbar"
      aria-label="Document extraction progress"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={displayPct}
      data-testid="doc-interactive-progress-bar"
      className="mb-5 rounded-2xl border border-[#F26419]/35 p-4 shadow-sm"
      style={{ backgroundColor: 'var(--bg-surface)' }}
    >
      {/* Top Row: Active Stage + Percentage + Elapsed Timer + Cancel */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="grid h-8 w-8 place-items-center rounded-full bg-[#F26419]/15 text-[#F26419]">
            <Loader2 className="h-4 w-4 animate-spin" />
          </span>
          <div>
            <div className="text-sm font-extrabold text-[var(--ink-primary)]">
              {statusMessage || `${STAGES[stageIndex]?.label ?? 'Processing'}...`}
            </div>
            <div className="font-mono text-[11px] text-[var(--ink-muted)]">
              {fileName ? `${fileName} · ` : ''}
              RAM-Only (0 B Disk) · {(activeElapsedMs / 1000).toFixed(1)}s
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="rounded-full bg-[#F26419]/15 px-2.5 py-0.5 font-mono text-xs font-extrabold text-[#F26419]">
            {displayPct}%
          </span>
          {onCancel && (
            <button
              type="button"
              data-testid="doc-progress-cancel-btn"
              onClick={onCancel}
              className="inline-flex items-center gap-1 rounded-full border border-[var(--border-hairline)] px-2.5 py-1 text-xs font-semibold text-[var(--ink-secondary)] hover:border-rose-500 hover:text-rose-600"
            >
              <X className="h-3.5 w-3.5" />
              Cancel
            </button>
          )}
        </div>
      </div>

      {/* Animated Gradient Progress Track */}
      <div
        className="mt-3 h-2.5 w-full overflow-hidden rounded-full"
        style={{ backgroundColor: 'var(--bg-subtle)' }}
      >
        <div
          className="h-full rounded-full bg-gradient-to-r from-[#F26419] via-[#2563EB] to-[#10B981] transition-[width] duration-200 ease-out"
          style={{ width: `${displayPct}%` }}
        />
      </div>

      {/* Interactive 5-Stage Milestone Pills */}
      <div className="mt-3 grid grid-cols-2 gap-1.5 sm:grid-cols-5">
        {STAGES.map((s, idx) => {
          const Icon = s.Icon;
          const isDone = idx < stageIndex;
          const isCurrent = idx === stageIndex;
          return (
            <div
              key={s.id}
              data-testid={`doc-progress-stage-${s.id}`}
              data-stage-state={isDone ? 'done' : isCurrent ? 'current' : 'pending'}
              className={`flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-[11px] font-semibold ${
                isCurrent
                  ? 'border-[#F26419] bg-[#F26419]/15 text-[#C2410C] dark:text-[#FF8C4B]'
                  : isDone
                    ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                    : 'border-[var(--border-hairline)] text-[var(--ink-muted)]'
              }`}
              style={{ backgroundColor: isCurrent || isDone ? undefined : 'var(--bg-subtle)' }}
            >
              {isDone ? (
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <Icon className={`h-3.5 w-3.5 shrink-0 ${isCurrent ? 'animate-pulse' : ''}`} />
              )}
              <span className="truncate">{s.label}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
