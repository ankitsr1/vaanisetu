import React, { useState } from 'react';
import { Link } from 'react-router-dom';

export function computeMonthlyCosts(minutes: number) {
  const sarvam = Math.round(minutes * 3.5);
  const bolna = Math.round(minutes * 5.52);
  const vaani =
    minutes <= 5000
      ? 2999
      : minutes <= 30000
        ? 14999
        : Math.round(14999 + (minutes - 30000) * 0.25);
  return {
    sarvam,
    bolna,
    vaani,
    savedMin: Math.max(0, sarvam - vaani),
    savedMax: Math.max(0, bolna - vaani),
  };
}

export const SavingsCalculator: React.FC<{ showPlanCta?: boolean }> = ({ showPlanCta = true }) => {
  const [minutes, setMinutes] = useState(25000);
  const costs = computeMonthlyCosts(minutes);

  return (
    <div className="vs-card grid items-center gap-7 p-6 lg:grid-cols-[1.15fr_0.85fr] lg:p-8">
      <div>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <label htmlFor="calc-mins-slider" className="text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-secondary)' }}>
            Monthly Voice Volume
          </label>
          <span className="font-mono-tabular text-2xl font-extrabold" style={{ color: 'var(--brand-saffron)' }}>
            {minutes.toLocaleString('en-IN')} mins / mo
          </span>
        </div>

        <input
          id="calc-mins-slider"
          data-testid="pricing-volume-slider"
          type="range"
          min={1000}
          max={100000}
          step={1000}
          value={minutes}
          onChange={(e) => setMinutes(Number(e.target.value))}
          className="mt-4 mb-2 h-2 w-full cursor-pointer"
          style={{ accentColor: 'var(--brand-saffron)' }}
        />

        <div className="font-mono-tabular flex justify-between text-xs" style={{ color: 'var(--ink-muted)' }}>
          <span>1,000 mins</span>
          <span>50,000 mins</span>
          <span>100,000 mins</span>
        </div>

        <div className="mt-6 grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl p-3.5" style={{ background: 'var(--bg-subtle)' }}>
            <div className="text-xs" style={{ color: 'var(--ink-muted)' }}>
              Sarvam Cloud (~₹3.50/min)
            </div>
            <div className="font-mono-tabular text-lg font-bold" style={{ color: 'var(--ink-primary)' }}>
              ₹{costs.sarvam.toLocaleString('en-IN')} / mo
            </div>
          </div>
          <div className="rounded-xl p-3.5" style={{ background: 'var(--bg-subtle)' }}>
            <div className="text-xs" style={{ color: 'var(--ink-muted)' }}>
              Bolna PAYG (~₹5.52/min)
            </div>
            <div className="font-mono-tabular text-lg font-bold" style={{ color: 'var(--ink-primary)' }}>
              ₹{costs.bolna.toLocaleString('en-IN')} / mo
            </div>
          </div>
        </div>
      </div>

      <div
        className="rounded-2xl border p-6 text-center"
        style={{
          background: 'var(--brand-emerald-soft)',
          borderColor: 'rgba(16,185,129,0.28)',
        }}
      >
        <div className="text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-emerald)' }}>
          VaaniSetu Hybrid Edge Cost
        </div>
        <div
          data-testid="calc-vaani-cost"
          className="font-mono-tabular mt-2 text-3xl font-extrabold sm:text-4xl"
          style={{ color: 'var(--brand-emerald)' }}
        >
          ₹{costs.vaani.toLocaleString('en-IN')} / mo
        </div>
        <p className="mt-2 text-sm" style={{ color: 'var(--ink-secondary)' }}>
          Estimated savings of{' '}
          <strong className="font-mono-tabular" style={{ color: 'var(--brand-emerald)' }}>
            ₹{costs.savedMin.toLocaleString('en-IN')} – ₹{costs.savedMax.toLocaleString('en-IN')} / mo
          </strong>{' '}
          with 0 B audio stored on disk.
        </p>
        {showPlanCta && (
          <Link
            to="/pricing"
            className="mt-4 inline-flex w-full items-center justify-center rounded-full px-5 py-2.5 text-sm font-bold text-white no-underline"
            style={{ background: 'var(--brand-saffron)' }}
          >
            Compare All Sovereign Plans →
          </Link>
        )}
      </div>
    </div>
  );
};
