import React, { useRef, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  ChevronDown,
  ClipboardCheck,
  Cpu,
  FileText,
  Glasses,
  Headphones,
  Menu,
  Mic,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
  Volume2,
  X,
} from 'lucide-react';
import { VERTICAL_PLAYBOOKS_6 } from '../data/verticals';
import { usePlatform } from '../context/usePlatform';

const PRODUCT_MENU = [
  {
    to: '/products/speech-to-speech',
    title: 'Real-Time Speech-to-Speech',
    desc: 'Speak any language & hear it live · Auto language detection · Group QR rooms',
    Icon: Mic,
  },
  {
    to: '/products/document-ai',
    title: '5-Pillar Document AI',
    desc: 'Upload IDs, bills, or PDFs · Extract fields, translate & 24 kHz read-aloud',
    Icon: FileText,
  },
  {
    to: '/products/opd-prescription',
    title: 'OPD Prescription Review',
    desc: 'Scan a complete handwritten sheet and review Indian medicine candidates',
    Icon: ClipboardCheck,
  },
  {
    to: '/products/voice-agents',
    title: 'Voice Agent Studio',
    desc: 'Create & test phone calling agents · Visual flow · TRAI 09:00–21:00 IST DND',
    Icon: Headphones,
  },
  {
    to: '/products/content-studio',
    title: 'Content Studio & Dubbing',
    desc: 'Generate natural 24 kHz voices · Line-by-line dubbing · Consent cloning',
    Icon: Volume2,
  },
  {
    to: '/products/smart-frame',
    title: 'Smart AI Frame™ (AR HUD)',
    desc: '3 interactive pillars: Q-Translate AI, Q-Vision camera & Q-AR Nexus HUD',
    Icon: Glasses,
  },
  {
    to: '/products/edge',
    title: 'Offline Edge & Mobile Packs',
    desc: '17 SHA-256 verified offline packs · Airplane Mode AI · Android & iOS',
    Icon: Cpu,
  },
  {
    to: '/developers',
    title: 'Branded API Hub & MCP',
    desc: 'Vaani-Pulse™ & Vaani-Vision™ Catalog · 11-Tool npx vaanisetu-mcp · Zero-Disk APIs',
    Icon: Sparkles,
  },
];

export const Navbar: React.FC = () => {
  const { theme, toggleTheme, use3D, toggle3D, backendStatus, rttMs, refreshKV } = usePlatform();
  const [openMenu, setOpenMenu] = useState<'products' | 'usecases' | null>(null);
  const openedByHoverRef = useRef<'products' | 'usecases' | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  const logoSrc =
    theme === 'dark' ? '/assets/branding/vaanisetu_mark_dark.png' : '/assets/branding/vaanisetu_mark_light.png';

  const statusText =
    backendStatus === 'live'
      ? `Live AI Ready · ${rttMs} ms`
      : backendStatus === 'connecting'
        ? 'Syncing KV...'
        : 'Interactive Preview';

  return (
    <>
      <div
        className="relative z-40 border-b px-3 py-2 text-center text-[11px] font-medium leading-snug break-words sm:px-4 sm:text-xs"
        style={{
          background: 'var(--bg-surface-solid)',
          borderColor: 'var(--border-hairline)',
          color: 'var(--ink-secondary)',
        }}
      >
        <span>
          ✦ VaaniSetu Sovereign Stack v2.8 · Built by{' '}
          <a
            href="https://www.quantummindnetwork.com"
            target="_blank"
            rel="noopener noreferrer"
            className="font-bold underline-offset-2 hover:underline"
            style={{ color: 'var(--ink-primary)' }}
          >
            Quantum Mind Network
          </a>{' '}
          · 22 Scheduled Indian Languages + English{' '}
        </span>
        <Link
          to="/products/speech-to-speech"
          className="ml-1 font-bold hover:underline"
          style={{ color: 'var(--brand-saffron)' }}
        >
          Try Sub-Second S2S →
        </Link>
      </div>

      <header
        className="sticky top-0 z-50 border-b backdrop-blur-xl"
        style={{ background: 'var(--bg-nav)', borderColor: 'var(--border-hairline)' }}
        onMouseLeave={() => {
          openedByHoverRef.current = null;
          setOpenMenu(null);
        }}
      >
        <div className="mx-auto flex h-[70px] max-w-[1260px] items-center justify-between gap-2 px-3 sm:gap-3 sm:px-6">
          <Link to="/" className="flex min-w-0 shrink-0 items-center gap-2 text-left no-underline sm:gap-2.5">
            <img
              src={logoSrc}
              alt="VaaniSetu logo"
              width={36}
              height={36}
              className="h-9 w-9 rounded-xl object-contain"
            />
            <div>
              <div className="text-base font-extrabold tracking-tight" style={{ color: 'var(--ink-primary)' }}>
                VaaniSetu
              </div>
              <div className="text-[11px] font-semibold leading-snug" style={{ color: 'var(--brand-saffron)' }}>
                वाणीसेतु · वाणीसेतुः
              </div>
            </div>
          </Link>

          {/* Desktop Navigation */}
          <nav aria-label="Primary" className="hidden items-center gap-1 lg:flex">
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  if (openedByHoverRef.current === 'products') {
                    openedByHoverRef.current = null;
                    setOpenMenu('products');
                    return;
                  }
                  setOpenMenu((m) => (m === 'products' ? null : 'products'));
                }}
                onMouseEnter={() => {
                  openedByHoverRef.current = 'products';
                  setOpenMenu('products');
                }}
                className="flex items-center gap-1 whitespace-nowrap rounded-lg px-2 py-2 text-[13px] font-semibold transition xl:px-3 xl:text-sm"
                style={{
                  color: location.pathname.startsWith('/products') ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
                }}
              >
                Products <ChevronDown className="h-3.5 w-3.5" />
              </button>
              {openMenu === 'products' && (
                <div
                  className="vs-card absolute left-0 top-full mt-2 grid w-[560px] grid-cols-2 gap-2 p-4"
                  style={{ background: 'var(--bg-surface-solid)', boxShadow: 'var(--shadow-float)' }}
                >
                  {PRODUCT_MENU.map(({ to, title, desc, Icon }) => (
                    <Link
                      key={to}
                      to={to}
                      onClick={() => setOpenMenu(null)}
                      className="flex items-start gap-3 rounded-xl p-2.5 no-underline transition hover:opacity-90"
                      style={{ background: 'var(--bg-subtle)' }}
                    >
                      <Icon className="mt-0.5 h-4 w-4 shrink-0" style={{ color: 'var(--brand-saffron)' }} />
                      <div>
                        <div className="text-sm font-bold" style={{ color: 'var(--ink-primary)' }}>
                          {title}
                        </div>
                        <div className="text-xs" style={{ color: 'var(--ink-muted)' }}>
                          {desc}
                        </div>
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </div>

            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  if (openedByHoverRef.current === 'usecases') {
                    openedByHoverRef.current = null;
                    setOpenMenu('usecases');
                    return;
                  }
                  setOpenMenu((m) => (m === 'usecases' ? null : 'usecases'));
                }}
                onMouseEnter={() => {
                  openedByHoverRef.current = 'usecases';
                  setOpenMenu('usecases');
                }}
                className="flex items-center gap-1 whitespace-nowrap rounded-lg px-2 py-2 text-[13px] font-semibold transition xl:px-3 xl:text-sm"
                style={{
                  color: location.pathname.startsWith('/use-cases') ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
                }}
              >
                Use Cases <ChevronDown className="h-3.5 w-3.5" />
              </button>
              {openMenu === 'usecases' && (
                <div
                  className="vs-card absolute left-0 top-full mt-2 w-[500px] p-4"
                  style={{ background: 'var(--bg-surface-solid)', boxShadow: 'var(--shadow-float)' }}
                >
                  <div className="grid grid-cols-2 gap-2">
                    {VERTICAL_PLAYBOOKS_6.map((uc) => (
                      <Link
                        key={uc.slug}
                        to={`/use-cases/${uc.slug}`}
                        onClick={() => setOpenMenu(null)}
                        className="rounded-xl p-2.5 no-underline transition hover:opacity-90"
                        style={{ background: 'var(--bg-subtle)' }}
                      >
                        <div className="text-sm font-bold" style={{ color: 'var(--ink-primary)' }}>
                          {uc.label}
                        </div>
                        <div className="text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                          {uc.badge}
                        </div>
                      </Link>
                    ))}
                  </div>
                  <Link
                    to="/partners"
                    onClick={() => setOpenMenu(null)}
                    className="mt-3 flex items-center justify-between rounded-xl px-3.5 py-2.5 text-xs font-extrabold text-white no-underline"
                    style={{ background: 'linear-gradient(90deg, var(--brand-saffron), #FF9F43)' }}
                  >
                    <span>White-Label Sovereign Partner Program (32–48% Margin)</span>
                    <span>Explore Partnership →</span>
                  </Link>
                </div>
              )}
            </div>

            <NavLink
              to="/pricing"
              className="shrink-0 whitespace-nowrap rounded-lg px-2 py-2 text-[13px] font-semibold no-underline outline-none focus-visible:ring-2 focus-visible:ring-[#F26419]/60 focus-visible:ring-offset-1 xl:px-3 xl:text-sm"
              style={({ isActive }) => ({
                color: isActive ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
              })}
            >
              Pricing
            </NavLink>
            <NavLink
              to="/partners"
              className="shrink-0 whitespace-nowrap rounded-lg px-2 py-2 text-[13px] font-semibold no-underline outline-none focus-visible:ring-2 focus-visible:ring-[#F26419]/60 focus-visible:ring-offset-1 xl:px-3 xl:text-sm"
              style={({ isActive }) => ({
                color: isActive ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
              })}
            >
              Partners
            </NavLink>
            <NavLink
              to="/developers"
              className="shrink-0 whitespace-nowrap rounded-lg px-2 py-2 text-[13px] font-semibold no-underline outline-none focus-visible:ring-2 focus-visible:ring-[#F26419]/60 focus-visible:ring-offset-1 xl:px-3 xl:text-sm"
              style={({ isActive }) => ({
                color: isActive ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
              })}
            >
              Developers
            </NavLink>
            <NavLink
              to="/security"
              className="shrink-0 whitespace-nowrap rounded-lg px-2 py-2 text-[13px] font-semibold no-underline outline-none focus-visible:ring-2 focus-visible:ring-[#F26419]/60 focus-visible:ring-offset-1 xl:px-3 xl:text-sm"
              style={({ isActive }) => ({
                color: isActive ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
              })}
            >
              Security
            </NavLink>
          </nav>

          {/* Right Action Controls */}
          <div className="flex min-w-0 shrink-0 items-center gap-1.5 sm:gap-2">
            <button
              type="button"
              onClick={() => void refreshKV(true)}
              data-testid="live-kv-status-pill"
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-1.5 text-[11px] font-semibold transition-[transform,border-color,box-shadow,opacity] sm:gap-2 sm:px-2.5 sm:text-xs"
              style={{
                backgroundColor: backendStatus === 'live' ? 'var(--brand-emerald-soft)' : 'var(--brand-blue-soft)',
                color: backendStatus === 'live' ? 'var(--brand-emerald)' : 'var(--brand-blue)',
                borderColor: backendStatus === 'live' ? 'rgba(16,185,129,0.28)' : 'rgba(37,99,235,0.25)',
              }}
              title="Click to refresh Cloudflare KV live server route"
            >
              <span className="h-2 w-2 shrink-0 rounded-full bg-current" />
              <span className="font-mono-tabular hidden xl:inline">{statusText}</span>
              <span className="font-mono-tabular xl:hidden">
                {backendStatus === 'live' ? `${rttMs} ms` : backendStatus === 'connecting' ? 'Sync...' : 'Preview'}
              </span>
            </button>

            <button
              type="button"
              onClick={toggle3D}
              data-testid="toggle-3d-btn"
              className="inline-flex h-9 items-center gap-1 rounded-xl border px-2 text-xs font-semibold xl:px-2.5"
              style={{
                background: 'var(--bg-surface-solid)',
                borderColor: 'var(--border-hairline)',
                color: 'var(--ink-primary)',
              }}
              title="Toggle 3D WebGL / Lite 2D"
            >
              ✦ <span className="hidden xl:inline">{use3D ? '3D: On' : '3D: Lite'}</span>
            </button>

            <button
              type="button"
              onClick={toggleTheme}
              data-testid="toggle-theme-btn"
              aria-label="Toggle Light or Dark mode"
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl border"
              style={{
                background: 'var(--bg-surface-solid)',
                borderColor: 'var(--border-hairline)',
                color: 'var(--ink-primary)',
              }}
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>

            <button
              type="button"
              onClick={() => navigate('/products/speech-to-speech')}
              className="hidden shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-3.5 py-2 text-xs font-bold text-white shadow-lg sm:inline-flex xl:px-4"
              style={{ background: 'var(--brand-saffron)' }}
            >
              Talk Live
            </button>

            <button
              type="button"
              onClick={() => setMobileOpen((o) => !o)}
              aria-label="Toggle navigation menu"
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl border lg:hidden"
              style={{
                background: 'var(--bg-surface-solid)',
                borderColor: 'var(--border-hairline)',
                color: 'var(--ink-primary)',
              }}
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
          </div>
        </div>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div
            className="max-h-[calc(100dvh-76px)] overflow-y-auto border-t px-4 py-4 lg:hidden"
            style={{ background: 'var(--bg-canvas)', borderColor: 'var(--border-hairline)' }}
          >
            <div className="grid gap-1.5">
              {PRODUCT_MENU.map(({ to, title }) => (
                <Link
                  key={to}
                  to={to}
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl px-3 py-2.5 text-sm font-semibold no-underline"
                  style={{ background: 'var(--bg-subtle)', color: 'var(--ink-primary)' }}
                >
                  {title}
                </Link>
              ))}
              <div className="mt-1 grid grid-cols-2 gap-1.5">
                {[
                  ['/use-cases', 'Use Cases'],
                  ['/partners', 'Partners'],
                  ['/pricing', 'Pricing'],
                  ['/developers', 'Developers'],
                  ['/security', 'Security'],
                ].map(([to, label]) => (
                  <Link
                    key={to}
                    to={to}
                    onClick={() => setMobileOpen(false)}
                    className="flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-semibold no-underline"
                    style={{ background: 'var(--bg-surface-solid)', color: 'var(--ink-primary)' }}
                  >
                    <ShieldCheck className="h-3.5 w-3.5" style={{ color: 'var(--brand-emerald)' }} />
                    {label}
                  </Link>
                ))}
              </div>
            </div>
          </div>
        )}
      </header>
    </>
  );
};
