import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, Volume2 } from 'lucide-react';
import { USE_CASE_PLAYBOOKS } from '../../data/languages';

const DEMO_CARDS = [
  {
    route: 'Kanpur → Madurai (HI → TA)',
    badge: 'CER 0.0 · REAL AI AUDIO',
    src: 'स्थानीय कला रूप या शिल्प होशंगाबाद ज़िले के लिए एक',
    tgt: 'ஹோஷங்காபாத் மாவட்டத்திற்கான உள்ளூர் கலை வடிவம் அல்லது கைவினை',
    file: '/assets/demo_audio/demo_hi_to_ta.wav',
  },
  {
    route: 'Hyderabad → Pune (TE → MR)',
    badge: 'CER 0.0 · REAL AI AUDIO',
    src: 'అమెరికా ఇంగ్లాండ్ ఇండియా రష్యా జపాన్',
    tgt: 'अमेरिका इंग्लंड भारत रशिया जपान',
    file: '/assets/demo_audio/demo_te_to_mr.wav',
  },
  {
    route: 'Chennai → Kanpur (TA → HI)',
    badge: 'VAANI-VOICE™ HD · 24 kHz',
    src: 'வணக்கம், இன்று வானிலை மிகவும் நன்றாக உள்ளது.',
    tgt: 'नमस्ते, आज मौसम बहुत सुहावना है।',
    file: '/assets/demo_audio/demo_ta_to_hi.wav',
  },
];

interface HomeLowerShowcasesProps {
  onPlayDemoSample: (url: string, label: string) => void;
}

export const HomeLowerShowcases: React.FC<HomeLowerShowcasesProps> = ({ onPlayDemoSample }) => {
  const [activeUseCase, setActiveUseCase] = useState(USE_CASE_PLAYBOOKS[0].id);
  const selectedUseCase = USE_CASE_PLAYBOOKS.find((u) => u.id === activeUseCase) ?? USE_CASE_PLAYBOOKS[0];

  return (
    <>
      {/* 4. Verified Real Audio Samples Strip */}
      <section id="samples" className="mx-auto max-w-[1260px] scroll-mt-24 px-4 py-12 sm:px-6">
        <div className="mx-auto mb-8 max-w-2xl text-center">
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Verified Real Audio Samples
          </span>
          <h2 className="font-display mt-2 text-3xl sm:text-4xl" style={{ color: 'var(--ink-primary)' }}>
            Hear VaaniSetu’s Own Voices Right Now
          </h2>
        </div>

        <div className="grid gap-5 md:grid-cols-3">
          {DEMO_CARDS.map((d) => (
            <div key={d.route} className="vs-card flex flex-col justify-between p-6">
              <div>
                <span
                  className="font-mono-tabular mb-3 inline-block rounded-lg px-2.5 py-1 text-[11px] font-bold"
                  style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
                >
                  {d.badge}
                </span>
                <h3 className="text-base font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                  {d.route}
                </h3>
                <p className="indic-safe mt-2.5 text-sm" style={{ color: 'var(--ink-muted)' }}>
                  {d.src}
                </p>
                <p className="indic-safe mt-2 text-base font-bold" style={{ color: 'var(--ink-primary)' }}>
                  {d.tgt}
                </p>
              </div>
              <button
                type="button"
                onClick={() => onPlayDemoSample(d.file, d.route)}
                className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-full border px-4 py-2 text-sm font-semibold transition-[transform,border-color,box-shadow,opacity]"
                style={{
                  backgroundColor: 'var(--bg-subtle)',
                  borderColor: 'var(--border-strong)',
                  color: 'var(--ink-primary)',
                }}
              >
                <Volume2 className="h-4 w-4" style={{ color: 'var(--brand-saffron)' }} /> Play Real Audio
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* 5. Industry Use-Case Switcher */}
      <section id="use-cases" className="mx-auto max-w-[1260px] scroll-mt-24 px-4 py-12 sm:px-6">
        <div className="mx-auto mb-7 max-w-2xl text-center">
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Built for Real Bharat
          </span>
          <h2 className="font-display mt-2 text-3xl sm:text-4xl" style={{ color: 'var(--ink-primary)' }}>
            Deploy Across High-Impact Indian Verticals
          </h2>
        </div>

        <div className="mb-6 flex flex-wrap justify-center gap-2">
          {USE_CASE_PLAYBOOKS.map((uc) => {
            const active = uc.id === activeUseCase;
            return (
              <button
                key={uc.id}
                type="button"
                onClick={() => setActiveUseCase(uc.id)}
                className="rounded-full border px-4 py-2 text-xs font-bold transition-[transform,border-color,box-shadow,opacity] sm:text-sm"
                style={{
                  backgroundColor: active ? 'var(--ink-primary)' : 'var(--bg-surface)',
                  color: active ? 'var(--bg-canvas)' : 'var(--ink-secondary)',
                  borderColor: active ? 'transparent' : 'var(--border-hairline)',
                }}
              >
                {uc.label}
              </button>
            );
          })}
        </div>

        <div className="vs-card grid items-center gap-6 p-6 md:grid-cols-2 lg:p-8">
          <div>
            <span
              className="font-mono-tabular mb-3 inline-block rounded-lg px-2.5 py-1 text-[11px] font-bold"
              style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
            >
              {selectedUseCase.badge}
            </span>
            <h3 className="text-2xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
              {selectedUseCase.title}
            </h3>
            <p className="mt-3 text-sm leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
              {selectedUseCase.description}
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <Link
                to={selectedUseCase.targetRoute}
                className="inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-bold text-white no-underline"
                style={{ background: 'var(--brand-saffron)' }}
              >
                Open Live Studio →
              </Link>
              <Link
                to="/use-cases"
                className="inline-flex items-center gap-2 rounded-full border px-4 py-2.5 text-sm font-semibold no-underline"
                style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
              >
                All 6 Verticals
              </Link>
            </div>
          </div>

          <div className="grid gap-3">
            {selectedUseCase.metrics.map((m) => (
              <div
                key={m}
                className="flex items-center gap-2.5 rounded-xl border p-3.5 text-sm font-bold"
                style={{
                  background: 'var(--bg-subtle)',
                  borderColor: 'var(--border-hairline)',
                  color: 'var(--ink-primary)',
                }}
              >
                <CheckCircle2 className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
                {m}
              </div>
            ))}
          </div>
        </div>
      </section>
    </>
  );
};
