import React from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Layers, MessageSquare, ShieldCheck } from 'lucide-react';
import { VERTICAL_PLAYBOOKS_6 } from '../data/verticals';
import { VerticalLiveSandbox } from '../components/usecases/VerticalLiveSandbox';

export const UseCasesPage: React.FC = () => {
  const { vertical } = useParams<{ vertical?: string }>();
  const focused = vertical
    ? VERTICAL_PLAYBOOKS_6.find((v) => v.slug === vertical.toLowerCase())
    : null;

  return (
    <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            {focused ? focused.badge : 'Enterprise Industry Verticals · Sovereign Bharat Stack'}
          </span>
          <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            {focused ? focused.title : 'Where Connectivity, Languages & Regulatory Sovereignty Matter'}
          </h1>
          {focused && (
            <p className="mt-2 max-w-3xl text-sm" style={{ color: 'var(--ink-secondary)' }}>
              {focused.summary}
            </p>
          )}
        </div>
        {focused && (
          <Link
            to="/use-cases"
            className="rounded-full border px-4 py-2 text-xs font-bold no-underline"
            style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
          >
            ← View All 6 Verticals
          </Link>
        )}
      </div>

      {/* Focused Single-Vertical KPI & Workflow Hero */}
      {focused && (
        <div className="vs-card mb-8 p-6 sm:p-8">
          <div className="mb-6 grid grid-cols-2 gap-4 md:grid-cols-4">
            <div className="rounded-xl p-4" style={{ background: 'var(--bg-subtle)' }}>
              <div className="font-mono-tabular text-2xl font-extrabold" style={{ color: 'var(--brand-saffron)' }}>
                ₹{focused.kpis.cost_per_min_inr.toFixed(2)}/min
              </div>
              <div className="text-xs font-semibold" style={{ color: 'var(--ink-muted)' }}>Avg Resolved Cost</div>
            </div>
            <div className="rounded-xl p-4" style={{ background: 'var(--bg-subtle)' }}>
              <div className="font-mono-tabular text-2xl font-extrabold" style={{ color: 'var(--brand-emerald)' }}>
                {focused.kpis.resolution_rate_pct}%
              </div>
              <div className="text-xs font-semibold" style={{ color: 'var(--ink-muted)' }}>Goal Resolution</div>
            </div>
            <div className="rounded-xl p-4" style={{ background: 'var(--bg-subtle)' }}>
              <div className="font-mono-tabular text-2xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                {focused.kpis.avg_handle_sec} s
              </div>
              <div className="text-xs font-semibold" style={{ color: 'var(--ink-muted)' }}>Avg Handle Time</div>
            </div>
            <div className="rounded-xl p-4" style={{ background: 'var(--bg-subtle)' }}>
              <div className="font-mono-tabular text-2xl font-extrabold" style={{ color: 'var(--brand-emerald)' }}>
                {focused.kpis.trai_violations}
              </div>
              <div className="text-xs font-semibold" style={{ color: 'var(--ink-muted)' }}>TRAI DND Violations</div>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div>
              <h2 className="mb-3 flex items-center gap-2 text-base font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                <Layers className="h-4 w-4" style={{ color: 'var(--brand-saffron)' }} /> Automated Vertical Workflows
              </h2>
              <div className="space-y-2">
                {focused.workflows.map((wf) => (
                  <div key={wf} className="flex items-center gap-2 rounded-xl border p-3 text-xs font-bold" style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)', color: 'var(--ink-primary)' }}>
                    <CheckCircle2 className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
                    {wf}
                  </div>
                ))}
              </div>
            </div>

            <div className="flex flex-col justify-between rounded-2xl border p-5" style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
              <div>
                <div className="mb-2 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-blue)' }}>
                  <MessageSquare className="h-4 w-4" /> Sample Vernacular Turn
                </div>
                <p className="text-sm font-bold" style={{ color: 'var(--ink-primary)' }}>
                  “{focused.sample_dialogue.user}”
                </p>
                <div className="font-mono-tabular mt-2 inline-block rounded px-2.5 py-1 text-[11px] font-bold" style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
                  Matched Intent: {focused.sample_dialogue.intent} (&lt; 250 ms)
                </div>
                <div className="mt-4 flex flex-wrap gap-1.5">
                  {focused.api_stack.map((apiId) => (
                    <span key={apiId} className="font-mono-tabular rounded-lg border px-2.5 py-1 text-[11px] font-bold" style={{ background: 'var(--bg-surface-solid)', borderColor: 'var(--border-hairline)', color: 'var(--ink-primary)' }}>
                      {apiId}
                    </span>
                  ))}
                </div>
              </div>

              <div className="mt-5 flex flex-wrap gap-3">
                <Link to={focused.target_route} className="inline-flex items-center gap-1.5 rounded-full px-5 py-2.5 text-xs font-bold text-white no-underline" style={{ background: 'var(--brand-saffron)' }}>
                  Launch Interactive Studio <ArrowRight className="h-3.5 w-3.5" />
                </Link>
                <Link to="/partners" className="inline-flex items-center gap-1.5 rounded-full border px-4 py-2.5 text-xs font-bold no-underline" style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}>
                  Deploy White-Label
                </Link>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* All 6 Vertical Cards Grid */}
      <VerticalLiveSandbox defaultText={focused?.sample_dialogue.user} />
      <div className="grid gap-6 md:grid-cols-2">
        {VERTICAL_PLAYBOOKS_6.map((u) => (
          <div id={u.slug} key={u.slug} className="vs-card flex scroll-mt-24 flex-col justify-between p-6">
            <div>
              <span className="font-mono-tabular mb-3 inline-block rounded-lg px-2.5 py-1 text-[11px] font-bold" style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
                {u.badge}
              </span>
              <h2 className="text-xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                {u.label}
              </h2>
              <p className="mt-2.5 text-sm leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
                {u.summary}
              </p>
              <div className="mt-4 grid gap-2">
                {u.workflows.map((m) => (
                  <div key={m} className="flex items-center gap-2 text-xs font-semibold" style={{ color: 'var(--ink-primary)' }}>
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
                    {m}
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t pt-4" style={{ borderColor: 'var(--border-hairline)' }}>
              <span className="font-mono-tabular inline-flex items-center gap-1 text-xs font-bold" style={{ color: 'var(--brand-saffron)' }}>
                <ShieldCheck className="h-3.5 w-3.5" /> ₹{u.kpis.cost_per_min_inr.toFixed(2)}/min · {u.kpis.resolution_rate_pct}% Res
              </span>
              <div className="flex gap-2">
                <Link to={`/use-cases/${u.slug}`} className="rounded-full border px-3.5 py-1.5 text-xs font-bold no-underline" style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}>
                  Playbook
                </Link>
                <Link to={u.target_route} className="inline-flex items-center gap-1 rounded-full px-4 py-1.5 text-xs font-bold text-white no-underline" style={{ background: 'var(--brand-saffron)' }}>
                  Try Studio →
                </Link>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
