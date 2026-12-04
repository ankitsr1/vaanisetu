import React from 'react';
import { LanguageMeta } from '../../data/languages';

export interface S2STurnEntry {
  id: string;
  srcLang: string;
  tgtLang: string;
  srcText: string;
  tgtText: string;
  meta: string;
}

interface S2SLiveStreamCardProps {
  tgtMeta: LanguageMeta;
  faceToFace: boolean;
  showWaterfall: boolean;
  stageStats: { asr: string; mt: string; tts: string; e2e: string };
  feed: S2STurnEntry[];
}

export const S2SLiveStreamCard: React.FC<S2SLiveStreamCardProps> = ({
  tgtMeta,
  faceToFace,
  showWaterfall,
  stageStats,
  feed,
}) => (
  <div
    className="vs-card flex flex-col justify-between p-6 transition-transform duration-300"
    style={{ transform: faceToFace ? 'rotate(180deg)' : 'none' }}
  >
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
          Live Bilingual Stream ({tgtMeta.nativeName})
        </h2>
        {showWaterfall && (
          <span className="font-mono-tabular text-xs font-bold" style={{ color: 'var(--brand-emerald)' }}>
            Last E2E TTFA: {stageStats.e2e}
          </span>
        )}
      </div>

      <div className="grid max-h-[440px] gap-3 overflow-y-auto pr-1">
        {feed.map((turn) => (
          <div
            key={turn.id}
            className="rounded-2xl border p-4"
            style={{
              background: 'var(--bg-subtle)',
              borderColor: 'var(--border-hairline)',
              direction: tgtMeta.rtl ? 'rtl' : 'ltr',
            }}
          >
            <div className="font-mono-tabular text-[11px] font-bold" style={{ color: 'var(--brand-saffron)' }}>
              {turn.meta}
            </div>
            <div className="indic-safe mt-1.5 text-sm" style={{ color: 'var(--ink-muted)' }}>
              “{turn.srcText}”
            </div>
            <div className="indic-safe mt-2 text-lg font-bold" style={{ color: 'var(--ink-primary)' }}>
              {turn.tgtText}
            </div>
          </div>
        ))}
      </div>
    </div>

    <div className="mt-5 grid gap-3">
      {showWaterfall && (
        <div
          className="rounded-xl border p-3.5"
          style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
        >
          <div
            className="mb-2 flex items-center justify-between text-[11px] font-extrabold uppercase tracking-wider"
            style={{ color: 'var(--ink-secondary)' }}
          >
            <span>Live Pipeline Telemetry Waterfall</span>
            <span className="font-mono-tabular" style={{ color: 'var(--brand-emerald)' }}>
              O(1) Glossaries · CUDA Stream
            </span>
          </div>
          <div className="grid grid-cols-3 gap-2 text-center text-xs">
            <div className="rounded-lg px-2 py-1.5" style={{ background: 'var(--bg-surface-solid)' }}>
              <div className="font-mono-tabular font-extrabold" style={{ color: 'var(--brand-saffron)' }}>
                {stageStats.asr}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                Dual Auto-LID
              </div>
            </div>
            <div className="rounded-lg px-2 py-1.5" style={{ background: 'var(--bg-surface-solid)' }}>
              <div className="font-mono-tabular font-extrabold" style={{ color: 'var(--brand-blue)' }}>
                {stageStats.mt}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                CT2 INT8 MT
              </div>
            </div>
            <div className="rounded-lg px-2 py-1.5" style={{ background: 'var(--bg-surface-solid)' }}>
              <div className="font-mono-tabular font-extrabold" style={{ color: 'var(--brand-emerald)' }}>
                {stageStats.tts}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                24 kHz TTFA
              </div>
            </div>
          </div>
        </div>
      )}

      <div
        className="flex flex-wrap items-center gap-1.5 rounded-xl border p-3 text-xs"
        style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-muted)' }}
      >
        <span>Single-pass O(L) phonetic normalization:</span>
        {['Kanpur', 'Chennai', 'Bengaluru', 'UPI', 'IRCTC', 'Aadhaar'].map((tok) => (
          <code
            key={tok}
            className="font-mono-tabular rounded px-1.5 py-0.5 text-[11px] font-bold"
            style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
          >
            {tok}
          </code>
        ))}
      </div>
    </div>
  </div>
);
