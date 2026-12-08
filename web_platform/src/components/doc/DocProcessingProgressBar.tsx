import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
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
  | 'finalizing'
  | 'completed';

export type DocPipelineStageId = Exclude<DocProgressStage, 'completed'>;

export interface DocProcessingProgressBarProps {
  active: boolean;
  completed?: boolean;
  runKey?: number | string;
  fileName?: string;
  stage: DocProgressStage;
  statusMessage?: string;
  serverPercent?: number | null;
  elapsedMs?: number | null;
  stageTimings?: Partial<Record<DocPipelineStageId, number>>;
  stageDetails?: Partial<Record<DocPipelineStageId, string>>;
  onCancel?: () => void;
  onDismiss?: () => void;
}

const STAGES: Array<{
  id: DocPipelineStageId;
  label: string;
  targetPct: number;
  defaultDetail: string;
  Icon: React.FC<{ className?: string }>;
}> = [
  {
    id: 'uploading',
    label: 'Upload & Validate',
    targetPct: 16,
    defaultDetail: 'Validated file bytes strictly in RAM with zero disk writes.',
    Icon: UploadCloud,
  },
  {
    id: 'enhancing',
    label: 'Auto-Crop & DPI Enhance',
    targetPct: 38,
    defaultDetail: 'Trimmed borders/watermarks and applied adaptive DPI upscaling.',
    Icon: Crop,
  },
  {
    id: 'ocr',
    label: 'GPU OCR & Anchors',
    targetPct: 64,
    defaultDetail: 'Extracted multilingual text spans and bound spatial BBox regions.',
    Icon: FileSearch,
  },
  {
    id: 'vlm_verify',
    label: 'VLM Smart Verify',
    targetPct: 88,
    defaultDetail: 'Cross-checked low-confidence fields with Vaani-Vision™ Pro consensus.',
    Icon: Cpu,
  },
  {
    id: 'finalizing',
    label: 'Clean Output Ready',
    targetPct: 98,
    defaultDetail: 'Formatted Clean Text, Key-Value schema, and JSON payload.',
    Icon: Sparkles,
  },
];

export const DocProcessingProgressBar: React.FC<DocProcessingProgressBarProps> = ({
  active,
  completed = false,
  runKey = 0,
  fileName,
  stage,
  statusMessage,
  serverPercent = null,
  elapsedMs = null,
  stageTimings = {},
  stageDetails = {},
  onCancel,
  onDismiss,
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
  const [uiState, setUiState] = useState<{
    runKey: number | string;
    compact: boolean;
    inspectedStage: DocPipelineStageId | null;
  }>({
    runKey,
    compact: false,
    inspectedStage: null,
  });

  const isCompleted = Boolean(!active && completed);
  const rawIdx = STAGES.findIndex((s) => s.id === stage);
  const stageIndex = isCompleted ? STAGES.length : Math.max(0, rawIdx);
  const stageFloor = isCompleted ? 100 : (STAGES[stageIndex]?.targetPct ?? 16);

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

  if (!active && !isCompleted) return null;

  const activeElapsedMs =
    isCompleted && elapsedMs !== null
      ? Math.max(0, elapsedMs)
      : tick.runKey === runKey
        ? tick.elapsedMs
        : elapsedMs ?? 0;
  const activeSmooth = tick.runKey === runKey ? Math.max(stageFloor, tick.smoothPct) : stageFloor;
  const displayPct = isCompleted
    ? 100
    : Math.min(99, Math.max(6, Math.round(serverPercent ?? activeSmooth)));
  const isCompact = isCompleted && uiState.runKey === runKey && uiState.compact;
  const inspectedStage = uiState.runKey === runKey ? uiState.inspectedStage : null;
  const inspectedMeta = inspectedStage
    ? STAGES.find((s) => s.id === inspectedStage) ?? null
    : null;
  const currentStageLabel = isCompleted
    ? statusMessage || 'Completed 100% · Clean Output Ready'
    : statusMessage || `${STAGES[stageIndex]?.label ?? 'Processing'}...`;

  return (
    <div
      role="progressbar"
      aria-label="Document extraction progress"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={displayPct}
      data-testid="doc-interactive-progress-bar"
      data-stage={isCompleted ? 'completed' : stage}
      className={`mb-5 min-w-0 max-w-full rounded-2xl border p-3.5 shadow-sm transition-colors sm:p-4 ${
        isCompleted ? 'border-emerald-500/45' : 'border-[#F26419]/35'
      }`}
      style={{ backgroundColor: 'var(--bg-surface)' }}
    >
      {/* Top Row: Active/Completed Stage + Percentage + Elapsed Timer + Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            className={`grid h-8 w-8 shrink-0 place-items-center rounded-full ${
              isCompleted
                ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400'
                : 'bg-[#F26419]/15 text-[#F26419]'
            }`}
          >
            {isCompleted ? (
              <CheckCircle2 className="h-4 w-4" />
            ) : (
              <Loader2 className="h-4 w-4 animate-spin" />
            )}
          </span>
          <div className="min-w-0">
            <div className="break-words text-sm font-extrabold text-[var(--ink-primary)]">
              {currentStageLabel}
            </div>
            <div className="break-words [overflow-wrap:anywhere] font-mono text-[11px] text-[var(--ink-muted)]">
              {fileName ? `${fileName} · ` : ''}
              RAM-Only (0 B Disk) · {(activeElapsedMs / 1000).toFixed(1)}s
            </div>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          <span
            data-testid="doc-progress-percent"
            className={`rounded-full px-2.5 py-0.5 font-mono text-xs font-extrabold ${
              isCompleted
                ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400'
                : 'bg-[#F26419]/15 text-[#F26419]'
            }`}
          >
            {displayPct}%
          </span>
          {active && onCancel && (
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
          {isCompleted && (
            <>
              <button
                type="button"
                data-testid="doc-progress-compact-toggle"
                onClick={() =>
                  setUiState((prev) => ({
                    runKey,
                    compact: !(prev.runKey === runKey && prev.compact),
                    inspectedStage: prev.runKey === runKey ? prev.inspectedStage : null,
                  }))
                }
                className="inline-flex items-center gap-1 rounded-full border border-[var(--border-hairline)] px-2.5 py-1 text-xs font-semibold text-[var(--ink-secondary)] hover:border-emerald-500"
              >
                {isCompact ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronUp className="h-3.5 w-3.5" />}
                {isCompact ? 'Details' : 'Compact'}
              </button>
              {onDismiss && (
                <button
                  type="button"
                  data-testid="doc-progress-dismiss-btn"
                  aria-label="Dismiss completed progress bar"
                  onClick={onDismiss}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:border-emerald-500"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </>
          )}
        </div>
      </div>

      {/* Animated Gradient Progress Track */}
      <div
        className="mt-3 h-2.5 w-full overflow-hidden rounded-full"
        style={{ backgroundColor: 'var(--bg-subtle)' }}
      >
        <div
          className={`h-full rounded-full transition-[width] duration-300 ease-out ${
            isCompleted
              ? 'bg-gradient-to-r from-emerald-500 via-teal-500 to-emerald-400'
              : 'bg-gradient-to-r from-[#F26419] via-[#2563EB] to-[#10B981]'
          }`}
          style={{ width: `${displayPct}%` }}
        />
      </div>

      {/* Interactive 5-Stage Milestone Pills */}
      {!isCompact && (
        <div className="mt-3 grid grid-cols-1 gap-1.5 sm:grid-cols-2 lg:grid-cols-5">
          {STAGES.map((s, idx) => {
            const Icon = s.Icon;
            const isDone = isCompleted || idx < stageIndex;
            const isCurrent = !isCompleted && idx === stageIndex;
            const isSelected = inspectedStage === s.id;
            const durMs = stageTimings[s.id];
            return (
              <button
                key={s.id}
                type="button"
                data-testid={`doc-progress-stage-${s.id}`}
                data-stage-state={isDone ? 'done' : isCurrent ? 'current' : 'pending'}
                aria-pressed={isSelected}
                onClick={() =>
                  setUiState((prev) => ({
                    runKey,
                    compact: false,
                    inspectedStage:
                      prev.runKey === runKey && prev.inspectedStage === s.id ? null : s.id,
                  }))
                }
                className={`flex min-w-0 items-center justify-between gap-1.5 rounded-xl border px-2.5 py-1.5 text-left text-[11px] font-semibold transition-colors ${
                  isCurrent
                    ? 'border-[#F26419] bg-[#F26419]/15 text-[#C2410C] dark:text-[#FF8C4B]'
                    : isDone
                      ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                      : 'border-[var(--border-hairline)] text-[var(--ink-muted)]'
                } ${isSelected ? 'ring-2 ring-[#2563EB]/45' : ''}`}
                style={{ backgroundColor: isCurrent || isDone ? undefined : 'var(--bg-subtle)' }}
              >
                <span className="flex min-w-0 items-center gap-1.5">
                  {isDone ? (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
                  ) : (
                    <Icon className={`h-3.5 w-3.5 shrink-0 ${isCurrent ? 'animate-pulse' : ''}`} />
                  )}
                  <span className="truncate">{s.label}</span>
                </span>
                {typeof durMs === 'number' && durMs >= 0 && (
                  <span className="shrink-0 font-mono text-[10px] opacity-80">
                    {(durMs / 1000).toFixed(1)}s
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Stage Detail Inspector */}
      {!isCompact && inspectedMeta && (
        <div
          data-testid="doc-progress-stage-inspector"
          className="mt-2.5 rounded-xl border border-[var(--border-hairline)] px-3 py-2 text-xs text-[var(--ink-secondary)]"
          style={{ backgroundColor: 'var(--bg-subtle)' }}
        >
          <strong className="text-[var(--ink-primary)]">{inspectedMeta.label}:</strong>{' '}
          {stageDetails[inspectedMeta.id] || inspectedMeta.defaultDetail}
        </div>
      )}
    </div>
  );
};
