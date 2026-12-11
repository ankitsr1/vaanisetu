import React, { Suspense, lazy, useEffect } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { PlatformProvider } from './context/PlatformContext';
import { Navbar } from './components/Navbar';
import { Footer } from './components/Footer';
import { HomePage } from './pages/HomePage';

const SpeechToSpeechPage = lazy(() =>
  import('./pages/SpeechToSpeechPage').then((m) => ({ default: m.SpeechToSpeechPage })),
);
const DocumentAiPage = lazy(() =>
  import('./pages/DocumentAiPage').then((m) => ({ default: m.DocumentAiPage })),
);
const OpdPrescriptionPage = lazy(() =>
  import('./pages/OpdPrescriptionPage').then((m) => ({ default: m.OpdPrescriptionPage })),
);
const VoiceAgentsPage = lazy(() =>
  import('./pages/VoiceAgentsPage').then((m) => ({ default: m.VoiceAgentsPage })),
);
const ContentStudioPage = lazy(() =>
  import('./pages/ContentStudioPage').then((m) => ({ default: m.ContentStudioPage })),
);
const EdgePacksPage = lazy(() =>
  import('./pages/EdgePacksPage').then((m) => ({ default: m.EdgePacksPage })),
);
const SmartFramePage = lazy(() =>
  import('./pages/SmartFramePage').then((m) => ({ default: m.SmartFramePage })),
);
const UseCasesPage = lazy(() =>
  import('./pages/UseCasesPage').then((m) => ({ default: m.UseCasesPage })),
);
const PricingPage = lazy(() =>
  import('./pages/PricingPage').then((m) => ({ default: m.PricingPage })),
);
const DevelopersPage = lazy(() =>
  import('./pages/DevelopersPage').then((m) => ({ default: m.DevelopersPage })),
);
const SecurityPage = lazy(() =>
  import('./pages/SecurityPage').then((m) => ({ default: m.SecurityPage })),
);
const PartnersPage = lazy(() =>
  import('./pages/PartnersPage').then((m) => ({ default: m.PartnersPage })),
);

const ROUTE_TITLES: Record<string, string> = {
  '/': 'VaaniSetu (वाणीसेतु) — Sovereign Voice, Document & Agent AI · Quantum Mind Network',
  '/products/speech-to-speech': 'Speech-to-Speech Hub (22 Languages + EN) — VaaniSetu',
  '/products/document-ai': '5-Pillar Document AI Studio — VaaniSetu',
  '/products/opd-prescription': 'Handwritten OPD Prescription Review — VaaniSetu',
  '/products/voice-agents': 'TRAI-Guarded Voice Agent Studio — VaaniSetu',
  '/products/content-studio': 'Content Studio (Voices · Dubbing · Cloning) — VaaniSetu',
  '/products/edge': 'Offline Edge & 17 Verified Mobile Packs — VaaniSetu',
  '/products/smart-frame': 'Smart AI Frame™ (Q-Translate · Q-Vision · Q-AR Nexus) — VaaniSetu',
  '/use-cases': 'Indian Vertical Playbooks & Unit Economics — VaaniSetu',
  '/use-cases/bfsi': 'BFSI & Loan Collections Voice AI — VaaniSetu',
  '/use-cases/recruitment': 'AI Recruitment Screening Voice Agents — VaaniSetu',
  '/use-cases/ecommerce': 'E-Commerce COD & NDR Voice Confirmation — VaaniSetu',
  '/use-cases/logistics': 'Logistics & Highway POD Voice + Document AI — VaaniSetu',
  '/use-cases/customer-support': 'Hospital OPDs & 24x7 Customer Support Voice AI — VaaniSetu',
  '/use-cases/bpo': 'Enterprise BPO & Sovereign VPC Contact Center AI — VaaniSetu',
  '/partners': 'White-Label Sovereign Voice Partner Program — VaaniSetu',
  '/pricing': 'Pricing & Hybrid Edge Cost Calculator — VaaniSetu',
  '/developers': 'Developers, Branded API Catalog & 11-Tool MCP — VaaniSetu',
  '/security': 'Security, ISO 27001, NIST AI RMF & DPDP Trust Center — VaaniSetu',
};

const ScrollAndTitleManager: React.FC = () => {
  const { pathname } = useLocation();
  useEffect(() => {
    document.title = ROUTE_TITLES[pathname] ?? ROUTE_TITLES['/'];
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
};

const RouteFallback: React.FC = () => (
  <div className="mx-auto max-w-4xl px-4 py-20 text-center text-sm font-semibold" style={{ color: 'var(--ink-muted)' }}>
    Loading Sovereign Studio...
  </div>
);

export const AppRoutes: React.FC = () => (
  <div className="relative min-h-screen w-full max-w-full overflow-x-clip">
    <div className="sovereign-aura" aria-hidden="true" />
    <Navbar />
    <main className="relative z-10 min-w-0">
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/products/speech-to-speech" element={<SpeechToSpeechPage />} />
          <Route path="/products/document-ai" element={<DocumentAiPage />} />
          <Route path="/products/opd-prescription" element={<OpdPrescriptionPage />} />
          <Route path="/products/voice-agents" element={<VoiceAgentsPage />} />
          <Route path="/products/content-studio" element={<ContentStudioPage />} />
          <Route path="/products/edge" element={<EdgePacksPage />} />
          <Route path="/products/smart-frame" element={<SmartFramePage />} />
          <Route path="/use-cases" element={<UseCasesPage />} />
          <Route path="/use-cases/:vertical" element={<UseCasesPage />} />
          <Route path="/partners" element={<PartnersPage />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path="/developers" element={<DevelopersPage />} />
          <Route path="/security" element={<SecurityPage />} />

          {/* Clean redirects for legacy Phase 18 semantic HTML routes */}
          <Route path="/speech-to-speech.html" element={<Navigate to="/products/speech-to-speech" replace />} />
          <Route path="/document-ai.html" element={<Navigate to="/products/document-ai" replace />} />
          <Route path="/voice-agents.html" element={<Navigate to="/products/voice-agents" replace />} />
          <Route path="/content-studio.html" element={<Navigate to="/products/content-studio" replace />} />
          <Route path="/edge.html" element={<Navigate to="/products/edge" replace />} />
          <Route path="/smart-glass.html" element={<Navigate to="/products/smart-frame" replace />} />
          <Route path="/use-cases.html" element={<Navigate to="/use-cases" replace />} />
          <Route path="/pricing.html" element={<Navigate to="/pricing" replace />} />
          <Route path="/developers.html" element={<Navigate to="/developers" replace />} />
          <Route path="/security.html" element={<Navigate to="/security" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </main>
    <Footer />
  </div>
);

export const App: React.FC = () => (
  <PlatformProvider>
    <BrowserRouter>
      <ScrollAndTitleManager />
      <AppRoutes />
    </BrowserRouter>
  </PlatformProvider>
);

export default App;
