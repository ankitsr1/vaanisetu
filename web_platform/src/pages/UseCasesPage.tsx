import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2 } from 'lucide-react';
import { USE_CASE_PLAYBOOKS } from '../data/languages';

export const UseCasesPage: React.FC = () => (
  <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
    <div className="mb-8 max-w-3xl">
      <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
        Indian Vertical Playbooks · Unit Economics &amp; Live Sandboxes
      </span>
      <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
        Deployed Where Connectivity, Languages &amp; Trust Matter Most
      </h1>
    </div>

    <div className="grid gap-6 md:grid-cols-2">
      {USE_CASE_PLAYBOOKS.map((uc) => (
        <article id={uc.id} key={uc.id} className="vs-card flex flex-col justify-between p-6">
          <div>
            <span
              className="font-mono-tabular mb-3 inline-block rounded-lg px-2.5 py-1 text-[11px] font-bold"
              style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
            >
              {uc.badge}
            </span>
            <h2 className="text-xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
              {uc.title}
            </h2>
            <p className="mt-2.5 text-sm leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
              {uc.description}
            </p>
            <div className="mt-4 grid gap-2">
              {uc.metrics.map((m) => (
                <div key={m} className="flex items-center gap-2 text-xs font-bold" style={{ color: 'var(--ink-primary)' }}>
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
                  {m}
                </div>
              ))}
            </div>
            <div className="mt-4 rounded-xl p-3 text-xs font-semibold" style={{ background: 'var(--bg-subtle)', color: 'var(--brand-saffron)' }}>
              {uc.economics}
            </div>
          </div>

          <Link
            to={uc.targetRoute}
            className="mt-5 inline-flex items-center gap-1.5 text-sm font-bold no-underline"
            style={{ color: 'var(--brand-saffron)' }}
          >
            Launch Matching VaaniSetu Studio <ArrowRight className="h-4 w-4" />
          </Link>
        </article>
      ))}
    </div>
  </div>
);
