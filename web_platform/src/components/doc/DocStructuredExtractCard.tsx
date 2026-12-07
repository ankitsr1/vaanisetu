import React, { useState } from 'react';
import { AlertTriangle, Check, Copy, Cpu, FileJson, ListChecks, RefreshCw } from 'lucide-react';

export interface DocStructuredExtractProps {
  gpuOnline: boolean;
  gpuMessage?: string;
  onRetryGpu: () => void;
  documentType: string;
  extractedData: Record<string, unknown>;
  missingFields: string[];
  droppedGarbageCount: number;
  lowDpiNote?: string | null;
  redacted?: boolean;
}

function formatKeyLabel(key: string): string {
  return key
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function formatValue(val: unknown): string {
  if (val === null || val === undefined || val === '') return '—';
  if (Array.isArray(val)) return val.map((v) => String(v)).join(', ');
  if (typeof val === 'object') return JSON.stringify(val);
  return String(val);
}

export const DocStructuredExtractCard: React.FC<DocStructuredExtractProps> = ({
  gpuOnline,
  gpuMessage,
  onRetryGpu,
  documentType,
  extractedData,
  missingFields,
  droppedGarbageCount,
  lowDpiNote,
  redacted = false,
}) => {
  const [viewMode, setViewMode] = useState<'kv' | 'json'>('kv');
  const [copied, setCopied] = useState(false);

  const entries = Object.entries(extractedData).filter(
    ([, v]) => v !== null && v !== undefined && String(v).trim() !== '',
  );

  const jsonPayload = JSON.stringify(
    {
      document_type: documentType,
      extracted_data: extractedData,
      missing_information: missingFields,
      redacted,
    },
    null,
    2,
  );

  const handleCopyJson = async () => {
    try {
      await navigator.clipboard.writeText(jsonPayload);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="mb-4 space-y-3">
      {!gpuOnline && (
        <div
          role="alert"
          data-testid="doc-gpu-offline-banner"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-950 dark:text-amber-200"
        >
          <div className="flex items-start gap-2.5">
            <Cpu className="mt-0.5 h-5 w-5 shrink-0 text-amber-600 dark:text-amber-400" />
            <div>
              <div className="font-bold">Laptop RTX 4060 GPU Server Is Offline</div>
              <p className="text-xs opacity-90">
                {gpuMessage ||
                  'Live GLM-OCR & high-accuracy 15–30 DPI extraction require your RTX 4060 daemon. Start start_vaanisetu_gpu.bat on your laptop and click Retry.'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onRetryGpu}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-amber-600/40 px-3.5 py-1.5 text-xs font-bold transition-opacity hover:opacity-90"
            style={{ backgroundColor: 'var(--bg-surface-solid)', color: 'var(--ink-primary)' }}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry GPU Link
          </button>
        </div>
      )}

      {lowDpiNote && (
        <div
          data-testid="doc-low-dpi-banner"
          className="rounded-xl border border-sky-500/30 bg-sky-500/10 px-3.5 py-2.5 text-xs font-semibold text-sky-900 dark:text-sky-200"
        >
          {lowDpiNote}
        </div>
      )}

      <div
        data-testid="doc-structured-extract-card"
        className="rounded-2xl border border-[var(--border-hairline)] p-4 sm:p-5"
        style={{ backgroundColor: 'var(--bg-surface)' }}
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-extrabold text-[var(--ink-primary)] sm:text-base">
              Extracted Data ({documentType.replace(/_/g, ' ')})
            </h3>
            <span
              className="rounded-full px-2.5 py-0.5 font-mono text-[11px] font-bold"
              style={{
                backgroundColor: redacted ? 'var(--brand-saffron-soft)' : 'var(--brand-emerald-soft)',
                color: redacted ? 'var(--brand-saffron)' : 'var(--brand-emerald)',
              }}
            >
              {redacted ? 'Redacted (DPDP)' : 'Unredacted · Full Output'}
            </span>
            {droppedGarbageCount > 0 && (
              <span
                className="rounded-full px-2.5 py-0.5 font-mono text-[11px] font-semibold text-[var(--ink-muted)]"
                style={{ backgroundColor: 'var(--bg-subtle)' }}
              >
                {droppedGarbageCount} noise tokens removed
              </span>
            )}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setViewMode('kv')}
              className="inline-flex items-center gap-1 rounded-full border px-3 py-1.5 text-xs font-bold"
              style={{
                backgroundColor: viewMode === 'kv' ? 'var(--ink-primary)' : 'transparent',
                color: viewMode === 'kv' ? 'var(--bg-canvas)' : 'var(--ink-secondary)',
                borderColor: viewMode === 'kv' ? 'transparent' : 'var(--border-hairline)',
              }}
            >
              <ListChecks className="h-3.5 w-3.5" />
              Key-Value
            </button>
            <button
              type="button"
              onClick={() => setViewMode('json')}
              className="inline-flex items-center gap-1 rounded-full border px-3 py-1.5 text-xs font-bold"
              style={{
                backgroundColor: viewMode === 'json' ? 'var(--ink-primary)' : 'transparent',
                color: viewMode === 'json' ? 'var(--bg-canvas)' : 'var(--ink-secondary)',
                borderColor: viewMode === 'json' ? 'transparent' : 'var(--border-hairline)',
              }}
            >
              <FileJson className="h-3.5 w-3.5" />
              JSON
            </button>
            <button
              type="button"
              onClick={() => void handleCopyJson()}
              className="inline-flex items-center gap-1 rounded-full border border-[var(--border-hairline)] px-3 py-1.5 text-xs font-semibold text-[var(--ink-primary)]"
              style={{ backgroundColor: 'var(--bg-subtle)' }}
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? 'Copied' : 'Copy JSON'}
            </button>
          </div>
        </div>

        {viewMode === 'kv' ? (
          entries.length > 0 ? (
            <dl className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {entries.map(([key, value]) => (
                <div
                  key={key}
                  className="rounded-xl border border-[var(--border-hairline)] px-3.5 py-2.5"
                  style={{ backgroundColor: 'var(--bg-subtle)' }}
                >
                  <dt className="font-mono text-[11px] font-bold uppercase tracking-wide text-[var(--ink-muted)]">
                    {formatKeyLabel(key)}
                  </dt>
                  <dd className="mt-1 break-words text-sm font-bold text-[var(--ink-primary)]">
                    {formatValue(value)}
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-sm text-[var(--ink-muted)]">
              No reliable fields extracted yet. Upload a document or retry with the RTX GPU online.
            </p>
          )
        ) : (
          <pre
            data-testid="doc-extracted-json-pre"
            className="scrollbar-sleek max-h-[340px] overflow-auto rounded-xl border border-[var(--border-hairline)] p-4 font-mono text-xs leading-relaxed text-[var(--ink-primary)]"
            style={{ backgroundColor: 'var(--bg-subtle)' }}
          >
            {jsonPayload}
          </pre>
        )}

        <div
          data-testid="doc-missing-fields-panel"
          className="mt-3 rounded-xl border border-[var(--border-hairline)] px-3.5 py-3"
          style={{ backgroundColor: 'var(--bg-subtle)' }}
        >
          <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wide text-[var(--ink-secondary)]">
            <AlertTriangle className="h-3.5 w-3.5 text-[#F26419]" />
            Missing Information ({missingFields.length})
          </div>
          {missingFields.length > 0 ? (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {missingFields.map((fieldKey) => (
                <span
                  key={fieldKey}
                  className="rounded-full border border-amber-500/35 bg-amber-500/10 px-2.5 py-0.5 font-mono text-xs font-semibold text-amber-800 dark:text-amber-300"
                >
                  {formatKeyLabel(fieldKey)} (Not Found)
                </span>
              ))}
            </div>
          ) : (
            <p className="mt-1 text-xs font-semibold text-emerald-700 dark:text-emerald-400">
              All expected fields for this document type were found cleanly.
            </p>
          )}
        </div>
      </div>
    </div>
  );
};
