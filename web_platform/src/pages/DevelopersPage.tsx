import React, { useEffect, useState } from 'react';
import { Activity, CheckCircle2, Play, Terminal } from 'lucide-react';
import { SdkQuickstart } from '../components/SdkQuickstart';
import { usePlatform } from '../context/usePlatform';

const STATIC_MODEL_FALLBACK = [
  { model_id: 'vad_silero', stage: 'vad', display_name: 'Silero VAD Endpointing', license_id: 'MIT', commercial_clean: true, vram_gb_est: 0.05 },
  { model_id: 'asr_indicconformer', stage: 'asr', display_name: 'IndicConformer Sherpa INT8 Dual-LID', license_id: 'MIT', commercial_clean: true, vram_gb_est: 0.2 },
  { model_id: 'mt_indictrans2_ct2', stage: 'mt', display_name: 'IndicTrans2 Direct 22×22 CT2 INT8', license_id: 'MIT', commercial_clean: true, vram_gb_est: 0.7 },
  { model_id: 'tts_mithi_v1', stage: 'tts', display_name: 'Oomni Mithi v1 Flash 24 kHz Streaming', license_id: 'Apache-2.0', commercial_clean: true, vram_gb_est: 0.8 },
  { model_id: 'vlm_glm_ocr', stage: 'document_vlm', display_name: 'Ollama glm-ocr:q8_0 + Stage-0 Office', license_id: 'MIT / Apache-2.0', commercial_clean: true, vram_gb_est: 1.8 },
  { model_id: 'vision_q_vision_edge', stage: 'vision_edge', display_name: 'Q-Vision AI Edge Detector + RapidOCR CUDA', license_id: 'Apache-2.0', commercial_clean: true, vram_gb_est: 0.25 },
  { model_id: 'ar_nexus_fusion', stage: 'ar_nexus', display_name: 'Q-AR Nexus Multimodal HUD & Wearable Mesh', license_id: 'MIT', commercial_clean: true, vram_gb_est: 0.15 },
];

export const DevelopersPage: React.FC = () => {
  const { backendStatus, api } = usePlatform();
  const [models, setModels] = useState<Array<Record<string, unknown>>>(STATIC_MODEL_FALLBACK);
  const [playgroundRes, setPlaygroundRes] = useState<string>(
    '{\n  "status": "ready",\n  "sovereign_own_models": true,\n  "third_party_ai_proxies": 0,\n  "mcp_tools": 11,\n  "eval_harness_gates": "23/23 PASS"\n}',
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
            eval_gates: 23,
          },
          null,
          2,
        ),
      );
      return;
    }
    try {
      const snap = await api.getModelRegistry();
      setPlaygroundRes(JSON.stringify({ vram: snap.vram, profile: snap.profile, model_count: snap.models.length }, null, 2));
    } catch (err) {
      setPlaygroundRes(String(err));
    }
  };

  return (
    <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            Developer Hub · Model Registry · 11-Tool MCP · 23-Gate Eval Harness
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
              <th className="py-2 pr-4">Stage</th>
              <th className="py-2 pr-4">Display Name</th>
              <th className="py-2 pr-4">License</th>
              <th className="py-2">Est. VRAM</th>
            </tr>
          </thead>
          <tbody>
            {models.map((m) => (
              <tr key={String(m.model_id)} className="border-b last:border-0" style={{ borderColor: 'var(--border-hairline)' }}>
                <td className="font-mono-tabular py-3 pr-4 font-bold" style={{ color: 'var(--brand-saffron)' }}>
                  {String(m.model_id)}
                </td>
                <td className="font-mono-tabular py-3 pr-4 uppercase">{String(m.stage)}</td>
                <td className="py-3 pr-4 font-semibold">{String(m.display_name)}</td>
                <td className="py-3 pr-4">
                  <span className="rounded px-2 py-0.5 font-bold" style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
                    {String(m.license_id)}
                  </span>
                </td>
                <td className="font-mono-tabular py-3">{String(m.vram_gb_est)} GB</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* SDK Quickstart + Live API Output */}
      <div className="mb-6 grid gap-6 lg:grid-cols-[1.35fr_0.65fr]">
        <SdkQuickstart />
        <div className="vs-card p-5">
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

      {/* 19-Gate Eval Harness + Quantum Mind Network Governance Banner */}
      <div id="eval-governance" className="vs-card flex scroll-mt-24 flex-wrap items-center justify-between gap-4 p-6">
        <div>
          <div className="text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-emerald)' }}>
            Quantum Mind Network · ISO 27001 &amp; NIST AI RMF Governance
          </div>
          <div className="mt-1 text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            23-Gate Eval Harness · O(1) Hot Paths · Memory-DoS &amp; Smart AI Frame HUD · Zero-Warning CI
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
          <CheckCircle2 className="h-4 w-4" /> Gate 19 Enforces Flagship UX, Edge Security &amp; GEO
        </span>
      </div>
    </div>
  );
};
