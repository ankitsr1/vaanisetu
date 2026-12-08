import React from 'react';
import { Link } from 'react-router-dom';
import { Download, FileUp, Loader2, MessageSquare, PhoneCall, Sparkles, Square, Volume2, X } from 'lucide-react';
import { LanguageMeta } from '../../data/languages';
import { usePlatform } from '../../context/usePlatform';
import { DEFAULT_PUBLIC_API_HTTP } from '../../lib/runtimeOrigin';
import { DocStructuredExtractCard, MissingFieldDetail } from './DocStructuredExtractCard';

export interface DocBBoxField {
  id: string;
  label: string;
  value: string;
  confidence: number;
  checksumBadge?: string;
  page?: number;
  hasRealCoords?: boolean;
  box: { top: string; left: string; width: string; height: string };
}

interface DocResultAndExportPanelProps {
  pillar: string;
  pillarBanner: string;
  targetLang: string;
  tgtMeta: LanguageMeta;
  redactPii: boolean;
  translateDoc: boolean;
  fields: DocBBoxField[];
  setFields: React.Dispatch<React.SetStateAction<DocBBoxField[]>>;
  activeFieldId: string;
  setActiveFieldId: (id: string) => void;
  extractedMd: string;
  setExtractedMd: (v: string) => void;
  translatedMd: string;
  setTranslatedMd: (v: string) => void;
  qaQuestion: string;
  setQaQuestion: (v: string) => void;
  qaAnswer: string;
  qaLoading: boolean;
  speakingState: 'idle' | 'loading' | 'playing';
  showApiModal: boolean;
  setShowApiModal: (v: boolean) => void;
  handleReadAloud: (overrideText?: string) => Promise<void>;
  handleStopSpeaking: () => void;
  handleAskDoc: () => Promise<void>;
  handleExportFormat: (fmt: 'csv' | 'xlsx' | 'docx' | 'md' | 'json') => Promise<void>;
  documentType: string;
  extractedData: Record<string, unknown>;
  missingFields: string[];
  missingDetails?: MissingFieldDetail[];
  cleanPlainText?: string;
  droppedGarbageCount: number;
  lowDpiNote?: string | null;
  isUploadedFile?: boolean;
  onAutoCropRescan?: () => void;
}

export const DocResultAndExportPanel: React.FC<DocResultAndExportPanelProps> = ({
  pillar,
  pillarBanner,
  targetLang,
  tgtMeta,
  redactPii,
  translateDoc,
  fields,
  setFields,
  activeFieldId,
  setActiveFieldId,
  extractedMd,
  setExtractedMd,
  translatedMd,
  setTranslatedMd,
  qaQuestion,
  setQaQuestion,
  qaAnswer,
  qaLoading,
  speakingState,
  showApiModal,
  setShowApiModal,
  handleReadAloud,
  handleStopSpeaking,
  handleAskDoc,
  handleExportFormat,
  documentType,
  extractedData,
  missingFields,
  missingDetails = [],
  cleanPlainText,
  droppedGarbageCount,
  lowDpiNote,
  onAutoCropRescan,
}) => {
  const { backendHttp, backendStatus, refreshKV } = usePlatform();
  const apiBase = backendHttp || DEFAULT_PUBLIC_API_HTTP;
  const hideLegacyExtractBoxes = pillar === 'extract';
  const gpuOfflineMsg =
    backendStatus === 'connecting'
      ? 'Connecting to your VaaniSetu Sovereign GPU engine... Live Vaani-Vision™ Pro & 15–30 DPI extraction will unlock once linked.'
      : undefined;
  return (
  <>
    <div className="vs-card flex min-w-0 max-w-full flex-col justify-between p-4 sm:p-6">
      <div className="min-w-0">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            Structured Result ({pillar.toUpperCase()})
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="explain-rx-aloud-btn"
              onClick={() => {
                const holderVal = String(
                  extractedData?.patient_name ||
                    extractedData?.holder_name ||
                    fields[0]?.value ||
                    'Patient',
                ).trim();
                const summary = cleanPlainText?.trim()
                  ? `Patient explanation in ${tgtMeta.name} (${holderVal}): ${cleanPlainText}`
                  : `Medication & document guidance in ${tgtMeta.name}: ${fields.map((f) => `${f.label}: ${f.value}`).join('. ')}`;
                void handleReadAloud(summary);
              }}
              className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold"
              style={{ borderColor: 'var(--brand-emerald)', color: 'var(--brand-emerald)', background: 'var(--bg-subtle)' }}
            >
              <Volume2 className="h-3.5 w-3.5" /> Explain Rx Aloud
            </button>
            <Link
              to={`/products/voice-agents?prefill_name=${encodeURIComponent(
                String(extractedData?.holder_name || extractedData?.patient_name || fields[0]?.value || 'SURUCHI DAS').trim(),
              )}&vertical=bfsi`}
              data-testid="kyc-voice-verify-link"
              className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold no-underline"
              style={{ borderColor: 'var(--brand-blue)', color: 'var(--brand-blue)', background: 'var(--bg-subtle)' }}
            >
              <PhoneCall className="h-3.5 w-3.5" /> Verify via Voice Call
            </Link>
            {speakingState === 'idle' ? (
              <button
                type="button"
                data-testid="doc-read-aloud-btn"
                onClick={() => void handleReadAloud()}
                className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-bold text-white"
                style={{ background: 'var(--brand-saffron)' }}
              >
                <Volume2 className="h-3.5 w-3.5" /> Read Aloud (24 kHz)
              </button>
            ) : (
              <button
                type="button"
                data-testid="doc-read-aloud-btn"
                onClick={handleStopSpeaking}
                className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-bold text-white"
                style={{ background: speakingState === 'loading' ? 'var(--ink-primary)' : 'var(--brand-emerald)' }}
              >
                {speakingState === 'loading' ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" /> Synthesizing (24 kHz)...
                  </>
                ) : (
                  <>
                    <Square className="h-3 w-3 fill-current" /> Stop Reading
                  </>
                )}
              </button>
            )}
          </div>
        </div>

        {pillarBanner && (
          <div
            data-testid="doc-pillar-banner"
            className="mb-3 break-words rounded-xl border px-3 py-2 text-xs font-bold"
            style={
              pillarBanner.startsWith('Upload Error:')
                ? {
                    background: 'rgba(220, 38, 38, 0.08)',
                    borderColor: '#dc2626',
                    color: '#dc2626',
                  }
                : {
                    background: 'var(--brand-emerald-soft)',
                    borderColor: 'var(--brand-emerald)',
                    color: 'var(--brand-emerald)',
                  }
            }
          >
            {pillarBanner}
          </div>
        )}

        <DocStructuredExtractCard
          gpuOnline={backendStatus === 'live'}
          gpuMessage={gpuOfflineMsg}
          onRetryGpu={() => void refreshKV(true)}
          onAutoCropRescan={onAutoCropRescan}
          documentType={documentType}
          extractedData={extractedData}
          missingFields={missingFields}
          missingDetails={missingDetails}
          cleanPlainText={cleanPlainText}
          droppedGarbageCount={droppedGarbageCount}
          lowDpiNote={lowDpiNote}
          redacted={redactPii}
        />

        {!hideLegacyExtractBoxes && (
          <>
            {/* Interactive Synchronized Field Chips */}
            <div className="mb-4 grid gap-2 sm:grid-cols-2">
              {fields.map((f) => {
                const isAct = f.id === activeFieldId;
                return (
                  <div
                    key={f.id}
                    onClick={() => setActiveFieldId(f.id)}
                    className="cursor-pointer rounded-xl border p-2.5 transition-[transform,border-color,box-shadow,opacity]"
                    style={{
                      backgroundColor: isAct ? 'var(--brand-saffron-soft)' : 'var(--bg-subtle)',
                      borderColor: isAct ? 'var(--brand-saffron)' : 'var(--border-hairline)',
                    }}
                  >
                    <div className="flex items-center justify-between text-[11px] font-bold" style={{ color: 'var(--ink-muted)' }}>
                      <span>{f.label}</span>
                      <span className="font-mono-tabular" style={{ color: 'var(--brand-emerald)' }}>
                        {Math.round(f.confidence * 100)}%
                      </span>
                    </div>
                    <textarea
                      aria-label={`Edit ${f.label}`}
                      value={f.value}
                      rows={2}
                      onChange={(e) =>
                        setFields((prev) => prev.map((x) => (x.id === f.id ? { ...x, value: e.target.value } : x)))
                      }
                      className="mt-1 w-full resize-none whitespace-normal break-words bg-transparent text-xs font-bold leading-snug focus:outline-none"
                      style={{ color: 'var(--ink-primary)' }}
                    />
                    {f.checksumBadge && (
                      <div className="mt-1 text-[10px] font-bold" style={{ color: 'var(--brand-emerald)' }}>
                        {f.checksumBadge}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Translated / Pillar Output Card */}
            <div className="mb-4 rounded-2xl border p-4" style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-[11px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-emerald)' }}>
                  {pillar === 'extract' && !translateDoc
                    ? 'Extracted Clean Summary'
                    : pillar !== 'parse'
                      ? `${pillar.toUpperCase()} Output (${tgtMeta.nativeName})`
                      : translateDoc
                        ? `Translated Output (${tgtMeta.nativeName})`
                        : 'Parsed Original Text'}
                </span>
                <span className="font-mono-tabular text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                  Null on absent fields ✓
                </span>
              </div>
              <textarea
                aria-label="Editable document output"
                data-testid="doc-output-editor"
                value={
                  pillar === 'translate' || ((pillar !== 'extract' || Boolean(translatedMd)) && (pillar !== 'parse' || translateDoc))
                    ? translatedMd
                    : extractedMd
                }
                onChange={(e) =>
                  pillar === 'translate' || ((pillar !== 'extract' || Boolean(translatedMd)) && (pillar !== 'parse' || translateDoc))
                    ? setTranslatedMd(e.target.value)
                    : setExtractedMd(e.target.value)
                }
                rows={5}
                className="indic-safe scrollbar-sleek min-h-[160px] max-h-[340px] w-full resize-y bg-transparent text-sm focus:outline-none"
                style={{ color: 'var(--ink-primary)', direction: tgtMeta.rtl ? 'rtl' : 'ltr' }}
              />
            </div>
          </>
        )}

        {/* Ask This Document (Grounded Q&A) */}
        <div className="mb-4 flex min-w-0 flex-col gap-2 sm:flex-row">
          <input
            aria-label="Ask this document a question"
            value={qaQuestion}
            onChange={(e) => setQaQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') void handleAskDoc();
            }}
            placeholder="Ask this document (e.g. What is the medicine dosage?)"
            className="vs-input min-w-0 text-xs"
          />
          <button
            type="button"
            disabled={qaLoading}
            onClick={() => void handleAskDoc()}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold text-white"
            style={{ background: 'var(--ink-primary)', color: 'var(--bg-canvas)' }}
          >
            {qaLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <MessageSquare className="h-3.5 w-3.5" />} Ask Doc
          </button>
        </div>

        {qaAnswer && (
          <div
            data-testid="doc-qa-answer"
            className="mb-4 rounded-xl p-3 text-xs font-medium"
            style={{ background: 'var(--brand-emerald-soft)', color: 'var(--ink-primary)' }}
          >
            <Sparkles className="mr-1 inline h-3.5 w-3.5" style={{ color: 'var(--brand-emerald)' }} />
            {qaAnswer}
          </div>
        )}
      </div>

      {/* Stateless RAM Export Buttons */}
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => void handleExportFormat('csv')}
          className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border px-2.5 py-1.5 text-[11px] font-bold"
          style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
        >
          <Download className="h-3.5 w-3.5" /> Export .csv
        </button>
        <button
          type="button"
          onClick={() => void handleExportFormat('xlsx')}
          className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border px-2.5 py-1.5 text-[11px] font-bold"
          style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
        >
          <Download className="h-3.5 w-3.5" /> Export .xlsx
        </button>
        <button
          type="button"
          onClick={() => void handleExportFormat('docx')}
          className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border px-2.5 py-1.5 text-[11px] font-bold"
          style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
        >
          <Download className="h-3.5 w-3.5" /> Export .docx
        </button>
        <button
          type="button"
          onClick={() => void handleExportFormat('md')}
          className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border px-2.5 py-1.5 text-[11px] font-bold"
          style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
        >
          <FileUp className="h-3.5 w-3.5" /> Export .md
        </button>
        <button
          type="button"
          onClick={() => void handleExportFormat('json')}
          className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border px-2.5 py-1.5 text-[11px] font-bold"
          style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
        >
          {'{}'} Export JSON + BBox
        </button>
      </div>
    </div>

    {showApiModal && (
      <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4">
        <div className="vs-card w-full max-w-2xl p-6" style={{ background: 'var(--bg-surface-solid)' }}>
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-base font-extrabold" style={{ color: 'var(--ink-primary)' }}>
              Document AI REST &amp; MCP API (<code className="font-mono-tabular">/v1/documents/{pillar === 'parse' ? 'process' : pillar === 'translate' ? 'translate-batch' : pillar}</code>)
            </h3>
            <button type="button" onClick={() => setShowApiModal(false)} aria-label="Close modal">
              <X className="h-5 w-5" />
            </button>
          </div>
          <pre
            className="overflow-x-auto rounded-xl p-4 text-xs"
            style={{ background: '#0F172A', color: '#E2E8F0' }}
          >{`curl -X POST ${apiBase}/v1/documents/${pillar === 'parse' ? 'process' : pillar === 'translate' ? 'translate-batch' : pillar} \\
  -F "file=@invoice_or_scan.pdf" \\
  -F "target_lang=${targetLang}" \\
  -F "redact_pii=${redactPii}"`}</pre>
        </div>
      </div>
    )}
  </>
  );
};
