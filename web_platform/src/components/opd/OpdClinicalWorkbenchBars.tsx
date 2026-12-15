import React from 'react';
import { AlertTriangle, CheckCircle2, FileJson, FlaskConical, HeartPulse, ShieldCheck } from 'lucide-react';
import type { OpdResult } from '../../lib/opdPrescription';
import { detectClientDuplicateSalts } from '../../lib/opdPrescription';

const STEP_LABELS = [
  '1. Scan Full Sheet',
  '2. Tap-to-Highlight & Confirm',
  '3. Speak in 22 Languages & Export',
] as const;

export const OpdGuidedStepper: React.FC<{ activeStep: 1 | 2 | 3 }> = ({ activeStep }) => (
  <nav aria-label="OPD workflow steps" className="mb-4 flex flex-wrap items-center gap-2">
    {STEP_LABELS.map((label, idx) => {
      const stepNum = (idx + 1) as 1 | 2 | 3;
      const done = activeStep > stepNum;
      const current = activeStep === stepNum;
      return (
        <span
          key={label}
          className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-bold"
          style={{
            background: current
              ? 'var(--brand-saffron)'
              : done
                ? 'var(--brand-emerald-soft)'
                : 'var(--bg-subtle)',
            borderColor: current
              ? 'var(--brand-saffron)'
              : done
                ? 'var(--brand-emerald)'
                : 'var(--border-hairline)',
            color: current
              ? '#FFFFFF'
              : done
                ? 'var(--brand-emerald)'
                : 'var(--ink-secondary)',
          }}
        >
          {done && <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />}
          {label}
        </span>
      );
    })}
  </nav>
);

export const OpdClinicalSignalsBar: React.FC<{ result: OpdResult }> = ({ result }) => {
  const vitals = Object.entries(result.vitals ?? {}).filter(([, val]) => Boolean(val));
  const labs = result.lab_orders ?? [];
  const ddiMsgs = Array.from(
    new Set([
      ...(result.ddi_warnings ?? []).map((w) => w.message),
      ...detectClientDuplicateSalts(result.medicines),
    ]),
  );

  return (
    <div className="my-3 grid gap-2.5">
      {(vitals.length > 0 || labs.length > 0) && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-subtle)] p-3 text-xs">
          {vitals.map(([k, v]) => (
            <span
              key={k}
              className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-canvas)] px-2.5 py-1 font-semibold"
            >
              <HeartPulse className="h-3.5 w-3.5 text-[var(--brand-emerald)]" aria-hidden="true" />
              {k.replace(/_/g, ' ')}: <strong>{v}</strong>
            </span>
          ))}
          {labs.map((lab) => (
            <span
              key={lab}
              className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-canvas)] px-2.5 py-1 font-semibold"
            >
              <FlaskConical className="h-3.5 w-3.5 text-[var(--brand-saffron)]" aria-hidden="true" />
              Lab: <strong>{lab}</strong>
            </span>
          ))}
        </div>
      )}

      {ddiMsgs.length > 0 && (
        <div
          role="note"
          className="flex items-start gap-2 rounded-xl border border-[var(--brand-saffron)] bg-[var(--bg-subtle)] p-3 text-xs font-semibold"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--brand-saffron)]" aria-hidden="true" />
          <div>
            {ddiMsgs.map((msg) => (
              <p key={msg}>{msg}</p>
            ))}
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-semibold text-[var(--ink-secondary)]">
        <span className="inline-flex items-center gap-1">
          <ShieldCheck className="h-3.5 w-3.5 text-[var(--brand-emerald)]" aria-hidden="true" />
          Pharmacist-in-the-Loop Data Management Co-Pilot · 0 Bytes Stored on Disk
        </span>
        <span className="inline-flex items-center gap-1">
          <FileJson className="h-3.5 w-3.5 text-[var(--brand-emerald)]" aria-hidden="true" />
          ABDM NRCeS FHIR R4 v6.5.0 Ready
        </span>
      </div>
    </div>
  );
};
