import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, FileText, Glasses, Headphones, Mic } from 'lucide-react';

const PILLAR_SHORTCUTS = [
  { label: 'Q-Translate AI™', to: '/products/smart-frame?pillar=q-translate' },
  { label: 'Q-Vision AI™', to: '/products/smart-frame?pillar=q-vision' },
  { label: 'Q-AR Nexus™', to: '/products/smart-frame?pillar=q-ar-nexus' },
];

const QUICK_TASKS = [
  {
    to: '/products/speech-to-speech',
    step: 'Live Voice',
    title: 'Translate Live Speech',
    desc: 'Speak any Indian language or English — auto-detected and spoken back in your language.',
    cta: 'Open Speech Studio',
    Icon: Mic,
  },
  {
    to: '/products/document-ai',
    step: 'Docs & Photos',
    title: 'Scan & Read a Document',
    desc: 'Upload IDs, bills, or PDFs — extract fields, translate, and hear 24 kHz audio.',
    cta: 'Open Document AI',
    Icon: FileText,
  },
  {
    to: '/products/smart-frame',
    step: '3 AR Pillars',
    title: 'Try Smart AI Frame™ (AR)',
    desc: 'Switch between live speech subtitles, camera sign scanner, or full AR glass assistant.',
    cta: 'Open Smart AI Frame',
    Icon: Glasses,
    shortcuts: PILLAR_SHORTCUTS,
  },
  {
    to: '/products/voice-agents',
    step: 'Phone Automation',
    title: 'Build a Voice Calling Agent',
    desc: 'Create Hindi, Tamil, or English phone agents with TRAI guardrails and test calls live.',
    cta: 'Open Voice Agents',
    Icon: Headphones,
  },
];

export const HomeQuickLauncher: React.FC = () => {
  return (
    <section
      data-testid="home-quick-launcher"
      aria-label="What would you like to do"
      className="mx-auto max-w-[1260px] px-4 pb-8 pt-2 sm:px-6"
    >
      <div className="mb-5 text-center">
        <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
          Start Here · Pick a Task
        </span>
        <h2 className="font-display mt-1 text-2xl sm:text-3xl" style={{ color: 'var(--ink-primary)' }}>
          What Would You Like To Do?
        </h2>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {QUICK_TASKS.map(({ to, step, title, desc, cta, Icon, shortcuts }) => (
          <div
            key={title}
            className="vs-card flex flex-col justify-between p-5"
          >
            <div>
              <div className="mb-3 flex items-center justify-between gap-2">
                <span
                  className="inline-flex h-9 w-9 items-center justify-center rounded-xl"
                  style={{ backgroundColor: 'var(--brand-saffron-soft)', color: 'var(--brand-saffron)' }}
                >
                  <Icon className="h-4 w-4" />
                </span>
                <span className="text-[11px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                  {step}
                </span>
              </div>
              <h3 className="text-base font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                {title}
              </h3>
              <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
                {desc}
              </p>
              {shortcuts && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {shortcuts.map((s) => (
                    <Link
                      key={s.to}
                      to={s.to}
                      className="rounded-full border px-2.5 py-0.5 text-[11px] font-bold no-underline transition-[border-color]"
                      style={{
                        backgroundColor: 'var(--bg-subtle)',
                        borderColor: 'var(--border-hairline)',
                        color: 'var(--brand-saffron)',
                      }}
                    >
                      {s.label}
                    </Link>
                  ))}
                </div>
              )}
            </div>

            <Link
              to={to}
              className="mt-4 inline-flex items-center gap-1.5 text-xs font-extrabold no-underline"
              style={{ color: 'var(--brand-saffron)' }}
            >
              {cta} <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        ))}
      </div>
    </section>
  );
};
