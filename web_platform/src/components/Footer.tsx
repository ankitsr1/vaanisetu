import React from 'react';
import { Link } from 'react-router-dom';
import { usePlatform } from '../context/usePlatform';

export const Footer: React.FC = () => {
  const { toast } = usePlatform();

  return (
    <footer
      className="relative z-10 mt-14 border-t py-12"
      style={{ background: 'var(--bg-surface)', borderColor: 'var(--border-hairline)' }}
    >
      <div className="mx-auto max-w-[1260px] px-4 sm:px-6">
        <div className="grid gap-8 md:grid-cols-2 lg:grid-cols-4">
          <div>
            <div className="text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
              VaaniSetu · वाणीसेतु
            </div>
            <p className="mt-2 max-w-xs text-sm" style={{ color: 'var(--ink-muted)' }}>
              India’s offline-first, 100% sovereign Speech-to-Speech, Document AI, and Voice Agent suite by{' '}
              <a
                href="https://www.quantummindnetwork.com"
                target="_blank"
                rel="noopener noreferrer"
                className="font-semibold hover:underline"
                style={{ color: 'var(--ink-primary)' }}
              >
                Quantum Mind Network
              </a>{' '}
              — Enterprise AI, Smart AI Frame (Q-Translate AI), and Quantum Computing with global R&amp;D in India &amp; Russia.
            </p>
          </div>

          <div>
            <h4 className="mb-3 text-xs font-extrabold tracking-widest uppercase" style={{ color: 'var(--ink-primary)' }}>
              Products
            </h4>
            <div className="grid gap-2 text-sm">
              <Link to="/products/speech-to-speech" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                Real-Time Speech-to-Speech
              </Link>
              <Link to="/products/document-ai" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                5-Pillar Document AI
              </Link>
              <Link to="/products/opd-prescription" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                OPD Prescription Review
              </Link>
              <Link to="/products/voice-agents" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                Voice Agent Studio
              </Link>
              <Link to="/products/content-studio" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                Content Studio &amp; Dubbing
              </Link>
              <Link to="/products/smart-frame" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                Smart AI Frame™ (Q-AR Nexus)
              </Link>
              <Link to="/products/edge" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                17 Offline Edge Packs
              </Link>
            </div>
          </div>

          <div>
            <h4 className="mb-3 text-xs font-extrabold tracking-widest uppercase" style={{ color: 'var(--ink-primary)' }}>
              Platform &amp; Developers
            </h4>
            <div className="grid gap-2 text-sm">
              <Link to="/use-cases" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                Indian Industry Use Cases
              </Link>
              <Link to="/pricing" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                Pricing &amp; Savings Calculator
              </Link>
              <Link to="/developers" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                Model Registry &amp; 11-Tool MCP
              </Link>
              <a
                href="https://github.com/ankitsr1/vaanisetu/releases/latest"
                target="_blank"
                rel="noopener noreferrer"
                className="no-underline hover:underline"
                style={{ color: 'var(--ink-muted)' }}
              >
                Android APK &amp; iOS IPA (v2.2.0)
              </a>
              <Link to="/partners" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                White-Label Partner Program
              </Link>
            </div>
          </div>

          <div>
            <h4 className="mb-3 text-xs font-extrabold tracking-widest uppercase" style={{ color: 'var(--ink-primary)' }}>
              Sovereignty &amp; Org
            </h4>
            <div className="grid gap-2 text-sm">
              <Link to="/security" className="no-underline hover:underline" style={{ color: 'var(--ink-muted)' }}>
                Security &amp; DPDP Trust Center
              </Link>
              <a
                href="https://www.quantummindnetwork.com"
                target="_blank"
                rel="noopener noreferrer"
                className="no-underline hover:underline"
                style={{ color: 'var(--ink-muted)' }}
              >
                Quantum Mind Network
              </a>
              <a
                href="mailto:ankit.srivastava@quantummindnetwork.com"
                className="no-underline hover:underline"
                style={{ color: 'var(--ink-muted)' }}
              >
                Ankit Srivastava (Principal Architect)
              </a>
              <button
                type="button"
                onClick={() => toast('DPDP Act 2023 Compliant: 0 bytes audio/doc retained on disk.')}
                className="text-left hover:underline"
                style={{ color: 'var(--brand-emerald)' }}
              >
                ✓ 0 B Audio Disk Guarantee
              </button>
            </div>
          </div>
        </div>

        <div
          className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t pt-5 text-xs"
          style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-muted)' }}
        >
          <span>© 2026 Quantum Mind Network · Principal Architect: Ankit Srivastava · ISO 27001 &amp; NIST AI RMF Aligned</span>
          <span className="font-mono-tabular">100% Own Sovereign Stack · Commercial-Clean Enterprise Track · v2.8.0-web</span>
        </div>
      </div>
    </footer>
  );
};
