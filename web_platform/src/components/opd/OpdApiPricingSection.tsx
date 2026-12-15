import React, { useMemo, useState } from 'react';
import { CheckCircle2, FileCode2, ShieldCheck } from 'lucide-react';
import { OPD_API_TIERS, type OpdApiTierSpec } from '../../data/pricing';

export const OpdApiPricingSection: React.FC<{ showCurlHint?: boolean }> = ({
  showCurlHint = false,
}) => {
  const [monthlyImgs, setMonthlyImgs] = useState(50000);
  const [voicePct, setVoicePct] = useState(25);
  const [selectedTier, setSelectedTier] = useState<OpdApiTierSpec['id']>('growth');

  const estimate = useMemo(() => {
    const tier = OPD_API_TIERS.find((t) => t.id === selectedTier) ?? OPD_API_TIERS[1];
    const overage = Math.max(0, monthlyImgs - tier.includedImgs);
    const ocrInr = tier.baseInr + overage * tier.overageInr;
    const voiceCalls = Math.round((monthlyImgs * voicePct) / 100);
    const voiceInr = voiceCalls * tier.voiceInr;
    const totalInr = Math.round(ocrInr + voiceInr);
    const effPerImg = monthlyImgs > 0 ? (ocrInr / monthlyImgs).toFixed(2) : '0.00';
    return { tier, ocrInr: Math.round(ocrInr), voiceInr: Math.round(voiceInr), totalInr, effPerImg };
  }, [monthlyImgs, voicePct, selectedTier]);

  return (
    <section
      aria-labelledby="opd-api-pricing-heading"
      className="vs-card mt-8 p-6"
    >
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl">
          <span
            className="text-xs font-extrabold uppercase tracking-[0.12em]"
            style={{ color: 'var(--brand-saffron)' }}
          >
            Third-Party OPD Prescription API · ABDM FHIR R4 v6.5.0 · SAC 998314
          </span>
          <h2
            id="opd-api-pricing-heading"
            className="font-display mt-1 text-2xl sm:text-3xl"
            style={{ color: 'var(--ink-primary)' }}
          >
            Per-Image OPD API Pricing &amp; Estimator (84.5%–94.4% Margin Structure)
          </h2>
          <p className="mt-1 text-xs leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
            Priced per full-page prescription image (up to 10 MiB / 20 MP) with 254k Indian catalog
            matching, Schedule H1/X flags, and optional 24 kHz 22-language audio — 0 Bytes PHI stored on disk.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <span
            className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-bold"
            style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
          >
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            16-Vector Zero-Trust Hardened
          </span>
          {showCurlHint && (
            <span
              className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-bold"
              style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-secondary)' }}
            >
              <FileCode2 className="h-3.5 w-3.5" aria-hidden="true" />
              POST /v1/opd/extract?format=abdm_fhir_r4
            </span>
          )}
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {OPD_API_TIERS.map((tier) => {
          const active = tier.id === selectedTier;
          return (
            <button
              key={tier.id}
              type="button"
              onClick={() => setSelectedTier(tier.id)}
              aria-pressed={active}
              className="flex flex-col justify-between rounded-2xl border p-4 text-left transition-[border-color,box-shadow]"
              style={{
                background: active ? 'var(--bg-subtle)' : 'var(--bg-surface-solid)',
                borderColor: active ? 'var(--brand-saffron)' : 'var(--border-hairline)',
                boxShadow: active ? '0 0 0 1px var(--brand-saffron)' : 'none',
              }}
            >
              <div>
                <div className="text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-saffron)' }}>
                  {tier.name}
                </div>
                <div className="font-mono-tabular mt-1.5 text-xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                  {tier.baseInr === 0 ? '₹0 / mo' : '₹' + tier.baseInr.toLocaleString('en-IN') + ' / mo'}
                </div>
                <div className="mt-1 text-[11px] font-semibold" style={{ color: 'var(--ink-secondary)' }}>
                  Includes {tier.includedImgs.toLocaleString('en-IN')} imgs · Overage ₹{tier.overageInr.toFixed(2)}/img
                </div>
                <div className="mt-1 text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                  24 kHz Voice add-on: ₹{tier.voiceInr.toFixed(2)}/Rx
                </div>
              </div>
              <div className="mt-3 flex items-start gap-1.5 text-[11px] font-medium" style={{ color: 'var(--ink-secondary)' }}>
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
                <span>{tier.summary}</span>
              </div>
            </button>
          );
        })}
      </div>

      <div
        className="mt-5 grid gap-4 rounded-2xl border p-4 sm:grid-cols-3 sm:items-center"
        style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
      >
        <label className="block text-xs font-bold" style={{ color: 'var(--ink-primary)' }}>
          Monthly Rx Volume: <span className="font-mono-tabular">{monthlyImgs.toLocaleString('en-IN')}</span> imgs
          <input
            type="range"
            min={500}
            max={500000}
            step={500}
            value={monthlyImgs}
            onChange={(e) => setMonthlyImgs(Number(e.target.value))}
            className="mt-2 block w-full accent-[var(--brand-saffron)]"
          />
        </label>

        <label className="block text-xs font-bold" style={{ color: 'var(--ink-primary)' }}>
          24 kHz Patient Audio Attach: <span className="font-mono-tabular">{voicePct}%</span>
          <input
            type="range"
            min={0}
            max={100}
            step={5}
            value={voicePct}
            onChange={(e) => setVoicePct(Number(e.target.value))}
            className="mt-2 block w-full accent-[var(--brand-emerald)]"
          />
        </label>

        <div className="rounded-xl border bg-[var(--bg-canvas)] p-3" style={{ borderColor: 'var(--border-hairline)' }}>
          <div className="text-[11px] font-bold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
            Estimated Monthly Spend ({estimate.tier.name})
          </div>
          <div className="font-mono-tabular mt-0.5 text-2xl font-extrabold" style={{ color: 'var(--brand-emerald)' }}>
            ₹{estimate.totalInr.toLocaleString('en-IN')} <span className="text-xs font-semibold text-[var(--ink-muted)]">+ 18% GST</span>
          </div>
          <div className="font-mono-tabular text-[11px] font-semibold" style={{ color: 'var(--ink-secondary)' }}>
            Effective OCR rate: ₹{estimate.effPerImg}/img · Voice: ₹{estimate.voiceInr.toLocaleString('en-IN')}
          </div>
        </div>
      </div>
    </section>
  );
};
