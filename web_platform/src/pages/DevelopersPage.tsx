import React, { useEffect, useState } from 'react';
import { Activity, CheckCircle2, Play, Terminal } from 'lucide-react';
import { SdkQuickstart } from '../components/SdkQuickstart';
import { OpdApiPricingSection } from '../components/opd/OpdApiPricingSection';
import { usePlatform } from '../context/usePlatform';

const STATIC_MODEL_FALLBACK = [
  { model_id: 'vaani-vad-v2', capability: 'Sub-20 ms Streaming VAD & Barge-In', display_name: 'Vaani-VAD™ Sub-20ms Streaming Endpoint', tier: 'Proprietary Sovereign' },
  { model_id: 'vaani-pulse-v2', capability: 'Auto-LID & < 250 ms Short-Reply ASR', display_name: 'Vaani-Pulse™ v2 Auto-LID & Short-Reply ASR', tier: 'Proprietary Sovereign' },
  { model_id: 'vaani-bridge-v2', capability: 'Direct 22×22 Indian Neural MT', display_name: 'Vaani-Bridge™ v2 Direct 22×22 Neural MT', tier: 'Proprietary Sovereign' },
  { model_id: 'vaani-voice-hd', capability: '24 kHz Clause-Streaming Neural TTS', display_name: 'Vaani-Voice™ HD 24 kHz Streaming Synthesis', tier: 'Proprietary Sovereign' },
  { model_id: 'vaani-vision-v2', capability: '15–30 DPI OCR & Vaani-Verify™ Consensus', display_name: 'Vaani-Vision™ Pro Multi-Pass OCR & Grounding', tier: 'Proprietary Sovereign' },
  { model_id: 'vaani-agent-v2', capability: 'TRAI DND State-Machine Orchestration', display_name: 'Vaani-Agent™ Deterministic State-Machine Orchestrator', tier: 'Proprietary Sovereign' },
  { model_id: 'q-ar-nexus-v2', capability: 'Wearable HUD & 6-DoF Spatial Anchors', display_name: 'Q-AR Nexus™ Multimodal Spatial HUD & Wearable Mesh', tier: 'Proprietary Sovereign' },
];

const CAPABILITY_BY_STAGE: Record<string, string> = {
  vad: 'Sub-20 ms Streaming VAD & Barge-In',
  asr: 'Auto-LID & < 250 ms Short-Reply ASR',
  mt: 'Direct 22×22 Indian Neural MT',
  tts: '24 kHz Clause-Streaming Neural TTS',
  document_vlm: '15–30 DPI OCR & Vaani-Verify™ Consensus',
  agent_llm: 'TRAI DND State-Machine Orchestration',
  ar_nexus: 'Wearable HUD & 6-DoF Spatial Anchors',
};

export const DevelopersPage: React.FC = () => {
  const { backendStatus, api } = usePlatform();
  const [models, setModels] = useState<Array<Record<string, unknown>>>(STATIC_MODEL_FALLBACK);
  const [playgroundRes, setPlaygroundRes] = useState<string>(
    '{\n  "status": "ready",\n  "sovereign_own_models": true,\n  "third_party_ai_proxies": 0,\n  "mcp_tools": 11,\n  "bytes_stored_on_disk": 0\n}',
  );

  useEffect(() => {
    if (backendStatus !== 'live') return;
    void api
      .getModelRegistry()
      .then((snap) => {
        if (Array.isArray(snap.models) && snap.models.length > 0) setModels(snap.models);
      })
      .catch(() => {
        setPlaygroundRes(
          JSON.stringify(
            {
              mode: 'fallback_registry',
              note: 'Live /api/v1/models/registry request unavailable; showing static verified registry.',
            },
            null,
            2,
          ),
        );
      });
  }, [api, backendStatus]);

  const probeRegistry = async () => {
    if (backendStatus !== 'live') {
      setPlaygroundRes(
        JSON.stringify(
          {
            mode: 'interactive_preview',
            sovereign_own_models: true,
            third_party_ai_proxies: 0,
            mcp_tools: 11,
            bytes_stored_on_disk: 0,
          },
          null,
          2,
        ),
      );
      return;
    }
    try {
      const snap = await api.getModelRegistry();
      setPlaygroundRes(
        JSON.stringify(
          {
            brand: snap.brand,
            sovereign_own_models: snap.sovereign_own_models,
            third_party_ai_proxies: snap.third_party_ai_proxies,
            model_count: snap.models.length,
          },
          null,
          2,
        ),
      );
    } catch (err) {
      setPlaygroundRes(String(err));
    }
  };

  return (
    <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Developer Hub · Branded API Catalog · 11-Tool MCP · Zero-Disk RAM Runtime
          </span>
          <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            Sovereign Own-Model Gateway &amp; APIs
          </h1>
        </div>
        <button
          type="button"
          onClick={() => void probeRegistry()}
          className="inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-xs font-bold text-white"
          style={{ background: 'var(--brand-saffron)' }}
        >
          <Play className="h-3.5 w-3.5" /> Ping /api/v1/models/registry
        </button>
      </div>

      {/* Model Registry Table */}
      <div id="model-registry" className="vs-card mb-6 scroll-mt-24 overflow-x-auto p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex flex-wrap items-center gap-2 text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            <span>Registered VaaniSetu Models</span>
            <code
              className="font-mono-tabular rounded-md px-2 py-0.5 text-xs font-bold"
              style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
            >
              third_party_ai_proxies: 0
            </code>
          </h2>
          <span className="font-mono-tabular inline-flex items-center gap-1.5 text-xs font-bold" style={{ color: 'var(--brand-emerald)' }}>
            <Activity className="h-3.5 w-3.5" /> {models.length} Active Engines
          </span>
        </div>
        <table className="w-full min-w-[640px] text-left text-xs">
          <thead>
            <tr className="border-b" style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-muted)' }}>
              <th className="py-2 pr-4">Model ID</th>
              <th className="py-2 pr-4">Display Name</th>
              <th className="py-2 pr-4">Capability</th>
              <th className="py-2 pr-4">Languages</th>
              <th className="py-2">Status</th>
            </tr>
          </thead>
          <tbody>
            {models.map((m) => (
              <tr key={String(m.model_id)} className="border-b last:border-0" style={{ borderColor: 'var(--border-hairline)' }}>
                <td className="font-mono-tabular whitespace-nowrap py-3 pr-4 font-bold" style={{ color: 'var(--brand-saffron)' }}>
                  {String(m.model_id)}
                </td>
                <td className="py-3 pr-4 font-semibold">{String(m.display_name)}</td>
                <td className="py-3 pr-4" style={{ color: 'var(--ink-secondary)' }}>
                  {String(m.capability || CAPABILITY_BY_STAGE[String(m.stage || '')] || 'Sovereign Inference')}
                </td>
                <td className="font-mono-tabular whitespace-nowrap py-3 pr-4">22 Indic + EN</td>
                <td className="whitespace-nowrap py-3">
                  <span className="inline-flex whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] font-bold" style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
                    Live · 0 Proxies
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* SDK Quickstart + Live API Output */}
      <div className="mb-6 grid gap-6 lg:grid-cols-[1.35fr_0.65fr]">
        <div className="min-w-0">
          <SdkQuickstart />
        </div>
        <div className="vs-card min-w-0 p-5">
          <div className="mb-2 flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--ink-secondary)' }}>
            <Terminal className="h-4 w-4" style={{ color: 'var(--brand-saffron)' }} />
            Interactive Playground Output
          </div>
          <pre
            className="font-mono-tabular overflow-x-auto rounded-xl border p-4 text-xs"
            style={{
              backgroundColor: 'var(--bg-subtle)',
              borderColor: 'var(--border-hairline)',
              color: 'var(--brand-emerald)',
            }}
          >
            {playgroundRes}
          </pre>
        </div>
      </div>

      {/* Metered OPD API Quickstart & Pricing Schedule */}
      <div className="mb-6">
        <OpdApiPricingSection showCurlHint />
      </div>

      {/* Zero-Disk Governance Banner */}
      <div id="eval-governance" className="vs-card flex scroll-mt-24 flex-wrap items-center justify-between gap-4 p-6">
        <div>
          <div className="text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-emerald)' }}>
            Quantum Mind Network · ISO 27001 &amp; NIST AI RMF Governance
          </div>
          <div className="mt-1 text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            Zero-Disk Architecture · Smart AI Frame™ · Enterprise Sovereignty
          </div>
          <p className="mt-1 text-xs" style={{ color: 'var(--ink-muted)' }}>
            Engineered by Quantum Mind Network (Enterprise AI, Smart AI Frame / Q-Translate AI &amp; Quantum Computing ·{' '}
            <a
              href="https://www.quantummindnetwork.com"
              target="_blank"
              rel="noopener noreferrer"
              className="font-semibold hover:underline"
              style={{ color: 'var(--brand-blue)' }}
            >
              quantummindnetwork.com
            </a>
            ).
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-bold" style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
          <CheckCircle2 className="h-4 w-4" /> DPDP Act 2023 &amp; Zero-Proxy Sovereign Stack
        </span>
      </div>
    </div>
  );
};
