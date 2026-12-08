import React, { useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  Cpu,
  Crop,
  FileJson,
  FileText,
  ListChecks,
  RefreshCw,
} from 'lucide-react';

export interface MissingFieldDetail {
  field: string;
  label: string;
  reason: string;
}

export interface DocStructuredExtractProps {
  gpuOnline: boolean;
  gpuMessage?: string;
  onRetryGpu: () => void;
  onAutoCropRescan?: () => void;
  documentType: string;
  extractedData: Record<string, unknown>;
  missingFields: string[];
  missingDetails?: MissingFieldDetail[];
  cleanPlainText?: string;
  droppedGarbageCount: number;
  lowDpiNote?: string | null;
  redacted?: boolean;
}

function formatKeyLabel(key: string): string {
  return key.replace(/_/g, ' ').replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function cleanValueText(val: unknown): string {
  if (val === null || val === undefined || val === '') return '';
  const raw = Array.isArray(val)
    ? val.map((v) => String(v)).join(', ')
    : typeof val === 'object'
      ? JSON.stringify(val)
      : String(val);
  return raw.replace(/__|[*`~#]+/g, '').replace(/\s{2,}/g, ' ').trim();
}

export const DocStructuredExtractCard: React.FC<DocStructuredExtractProps> = ({
  gpuOnline,
  gpuMessage,
  onRetryGpu,
  onAutoCropRescan,
  documentType,
  extractedData,
  missingFields,
  missingDetails = [],
  cleanPlainText,
  droppedGarbageCount,
  lowDpiNote,
  redacted = false,
}) => {
  const [viewMode, setViewMode] = useState<'kv' | 'json' | 'text'>('text');
  const [copiedTarget, setCopiedTarget] = useState<'text' | 'json' | null>(null);

  const entries = Object.entries(extractedData)
    .map(([k, v]) => [k, cleanValueText(v)] as const)
    .filter(([, v]) => v.length > 0);

  const cleanObject = Object.fromEntries(entries);
  const jsonPayload = JSON.stringify(
    {
      document_type: documentType,
      extracted_data: cleanObject,
      missing_information: missingFields,
      redacted,
    },
    null,
    2,
  );

  const formattedPlainText =
    (cleanPlainText ||
      [
        `Document Category: ${documentType.replace(/_/g, ' ')}`,
        ...entries.map(([k, v]) => `${formatKeyLabel(k)}: ${v}`),
        ...(missingFields.length > 0
          ? [`Missing Information: ${missingFields.map(formatKeyLabel).join(', ')}`]
          : []),
      ].join('\n'))
      .replace(/^\s*(?:#{1,6}\s*|[-*•]+\s+)/gm, '')
      .replace(/^\s*[-*_]{3,}\s*$/gm, '')
      .replace(/__|[*`~#]+/g, '')
      .trim();

  const detailByField = new Map(missingDetails.map((d) => [d.field, d]));

  const handleCopy = async (kind: 'text' | 'json') => {
    const content = kind === 'text' ? formattedPlainText : jsonPayload;
    try {
      await navigator.clipboard.writeText(content);
      setCopiedTarget(kind);
      setTimeout(() => setCopiedTarget((prev) => (prev === kind ? null : prev)), 2000);
    } catch {
      setCopiedTarget(null);
    }
  };

  return (
    <div className="mb-4 space-y-3">
      {!gpuOnline && (
        <div
          role="alert"
          data-testid="doc-gpu-offline-banner"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm"
          style={{ color: 'var(--ink-primary)' }}
        >
          <div className="flex items-start gap-2.5">
            <Cpu className="mt-0.5 h-5 w-5 shrink-0" style={{ color: 'var(--brand-saffron)' }} />
            <div>
              <div className="font-bold">VaaniSetu Sovereign GPU Engine Is Offline</div>
              <p className="text-xs" style={{ color: 'var(--ink-secondary)' }}>
                {gpuMessage ||
                  'Live Vaani-Vision™ Pro and 15–30 DPI auto-crop extraction require your Sovereign GPU server. Click Retry Link when online.'}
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
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-500/35 bg-sky-500/10 px-3.5 py-2.5 text-xs font-semibold"
          style={{ color: 'var(--ink-primary)' }}
        >
          <span>{lowDpiNote}</span>
          {onAutoCropRescan && (
            <button
              type="button"
              onClick={onAutoCropRescan}
              className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-sky-500/40 px-3 py-1 font-bold"
              style={{ backgroundColor: 'var(--bg-surface-solid)', color: 'var(--ink-primary)' }}
            >
              <Crop className="h-3.5 w-3.5" />
              Crop &amp; Enhance Re-Scan
            </button>
          )}
        </div>
      )}

      <div
        data-testid="doc-structured-extract-card"
        className="min-w-0 max-w-full rounded-2xl border border-[var(--border-hairline)] p-3.5 sm:p-5"
        style={{ backgroundColor: 'var(--bg-surface)' }}
      >
        <div className="mb-4 space-y-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="break-words text-base font-extrabold text-[var(--ink-primary)]">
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

          <div className="flex flex-wrap items-center gap-1.5 sm:flex-nowrap">
            {(
              [
                { id: 'text', label: 'Clean Text', Icon: FileText },
                { id: 'kv', label: 'Key-Value', Icon: ListChecks },
                { id: 'json', label: 'JSON', Icon: FileJson },
              ] as const
            ).map(({ id, label, Icon }) => (
              <button
                key={id}
                type="button"
                aria-pressed={viewMode === id}
                onClick={() => setViewMode(id)}
                className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-1 text-[11px] font-bold"
                style={{
                  backgroundColor: viewMode === id ? 'var(--ink-primary)' : 'transparent',
                  color: viewMode === id ? 'var(--bg-canvas)' : 'var(--ink-secondary)',
                  borderColor: viewMode === id ? 'transparent' : 'var(--border-hairline)',
                }}
              >
                <Icon className="h-3 w-3" />
                {label}
              </button>
            ))}
            <button
              type="button"
              data-testid="doc-copy-text-btn"
              onClick={() => void handleCopy('text')}
              className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[var(--border-hairline)] px-2.5 py-1 text-[11px] font-semibold text-[var(--ink-primary)]"
              style={{ backgroundColor: 'var(--bg-subtle)' }}
            >
              {copiedTarget === 'text' ? (
                <Check className="h-3 w-3 text-emerald-600" />
              ) : (
                <Copy className="h-3 w-3" />
              )}
              {copiedTarget === 'text' ? 'Copied Text' : 'Copy Text'}
            </button>
            <button
              type="button"
              data-testid="doc-copy-json-btn"
              onClick={() => void handleCopy('json')}
              className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[var(--border-hairline)] px-2.5 py-1 text-[11px] font-semibold text-[var(--ink-primary)]"
              style={{ backgroundColor: 'var(--bg-subtle)' }}
            >
              {copiedTarget === 'json' ? (
                <Check className="h-3 w-3 text-emerald-600" />
              ) : (
                <Copy className="h-3 w-3" />
              )}
              {copiedTarget === 'json' ? 'Copied JSON' : 'Copy JSON'}
            </button>
          </div>
        </div>

        {viewMode === 'kv' &&
          (entries.length > 0 ? (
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
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-sm text-[var(--ink-muted)]">
              No reliable fields extracted yet. Upload a document or retry with the Sovereign GPU online.
            </p>
          ))}

        {viewMode === 'json' && (
          <pre
            data-testid="doc-extracted-json-pre"
            className="scrollbar-sleek max-h-[340px] max-w-full overflow-auto whitespace-pre-wrap break-words rounded-xl border border-[var(--border-hairline)] p-3.5 font-mono text-xs leading-relaxed text-[var(--ink-primary)] sm:p-4"
            style={{ backgroundColor: 'var(--bg-subtle)' }}
          >
            {jsonPayload}
          </pre>
        )}

        {viewMode === 'text' && (
          <pre
            data-testid="doc-clean-plain-text"
            className="scrollbar-sleek max-h-[340px] max-w-full overflow-auto whitespace-pre-wrap break-words rounded-xl border border-[var(--border-hairline)] p-3.5 font-sans text-sm leading-relaxed text-[var(--ink-primary)] sm:p-4"
            style={{ backgroundColor: 'var(--bg-subtle)' }}
          >
            {formattedPlainText}
          </pre>
        )}

        <div
          data-testid="doc-missing-fields-panel"
          className="mt-4 rounded-xl border border-[var(--border-hairline)] px-3.5 py-3"
          style={{ backgroundColor: 'var(--bg-subtle)' }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wide text-[var(--ink-secondary)]">
              <AlertTriangle className="h-3.5 w-3.5 text-[#F26419]" />
              Missing / Unreadable Information ({missingFields.length})
            </div>
            {missingFields.length > 0 && onAutoCropRescan && (
              <button
                type="button"
                onClick={onAutoCropRescan}
                className="inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11px] font-bold text-white"
                style={{ backgroundColor: 'var(--brand-saffron)' }}
              >
                <Crop className="h-3 w-3" />
                Auto-Crop &amp; Retry
              </button>
            )}
          </div>
          {missingFields.length > 0 ? (
            <ul className="mt-2 space-y-1.5">
              {missingFields.map((fieldKey) => {
                const detail = detailByField.get(fieldKey);
                return (
                  <li
                    key={fieldKey}
                    className="rounded-lg border border-amber-500/35 bg-amber-500/10 px-3 py-2 text-xs"
                    style={{ color: 'var(--ink-primary)' }}
                  >
                    <strong className="font-bold">
                      {detail?.label || formatKeyLabel(fieldKey)} (Not Found):{' '}
                    </strong>
                    <span>
                      {detail?.reason ||
                        'Unable to read reliably in this image. Try cropping closer or improving lighting.'}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="mt-1 text-xs font-semibold" style={{ color: 'var(--brand-emerald)' }}>
              All expected fields for this document type were found cleanly.
            </p>
          )}
        </div>
      </div>
    </div>
  );
};
