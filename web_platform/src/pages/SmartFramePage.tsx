import React, { useState } from 'react';
import { Eye, Glasses, Headphones, Layers, MapPin, ShieldCheck, Sparkles } from 'lucide-react';
import {
  HOMETOWN_PRESETS,
  LANGUAGES_23,
  formatLanguageDisplayName,
  getLanguageMeta,
  resolveHometownOrPin,
} from '../data/languages';
import {
  SMART_FRAME_SCENARIOS,
  SmartFrameScenarioId,
  getSmartFrameScenario,
} from '../data/smartFrameScenarios';
import { SmartFrameAnalysisResponse } from '../lib/apiClient';
import { usePlatform } from '../context/usePlatform';
import { ArHudViewport } from '../components/smartframe/ArHudViewport';
import { SmartFrameMeshSidebar } from '../components/smartframe/SmartFrameMeshSidebar';

const PILLARS = [
  {
    name: 'Q-Translate AI™',
    tag: 'SUB-SECOND STREAM · 22 LANGS',
    summary:
      'Noise-robust Silero VAD + GTCRN capture, dual-hypothesis Auto-LID, semantic IndicTrans2 alignment, and edge-cloud neural handoff with 0 B retained on disk.',
    Icon: Headphones,
    accent: 'var(--brand-saffron)',
  },
  {
    name: 'Q-Vision AI™',
    tag: 'APACHE-2.0 · 0 AGPL CODE',
    summary:
      'Lightweight edge object proposals (RF-DETR-N / D-FINE-N ONNX + OpenCV contours), CUDA RapidOCR + glm-ocr:q8_0 escalation, DPDP redaction, and scene grounding.',
    Icon: Eye,
    accent: 'var(--brand-blue)',
  },
  {
    name: 'Q-AR Nexus™',
    tag: '6-DOF TRACKING · 60 FPS HUD',
    summary:
      'Sub-latency sync engine with O(1) EMA spatial anchor smoothing, 6-DoF optical reticle parallax, QR Bridge Room glass captions, and Wearable AI Agent Mesh.',
    Icon: Layers,
    accent: 'var(--brand-emerald)',
  },
];

export const SmartFramePage: React.FC = () => {
  const { targetLang, setTargetLang, hometownLabel, toast } = usePlatform();
  const [scenarioId, setScenarioId] = useState<SmartFrameScenarioId>('industrial');
  const [pinQuery, setPinQuery] = useState(hometownLabel || 'Ahmedabad');
  const [bridgeRoomCode, setBridgeRoomCode] = useState('');
  const [analysis, setAnalysis] = useState<SmartFrameAnalysisResponse | null>(null);
  const [syncLogs, setSyncLogs] = useState<Array<{ id: string; tag: string; msg: string }>>([
    { id: 's1', tag: 'Speech Engine', msg: 'Silero VAD + IndicConformer + Mithi 24 kHz standing by.' },
    { id: 's2', tag: 'Q-Vision AI', msg: 'RapidOCR + Apache-2.0 edge region detector active (0 AGPL).' },
    { id: 's3', tag: 'Q-AR Nexus', msg: 'EMA SpatialAnchorTracker (32 slots) initialized · 0 B disk.' },
  ]);

  const activeScenario = getSmartFrameScenario(scenarioId);
  const tgtMeta = getLanguageMeta(targetLang);

  const pushSyncLog = (tag: string, msg: string) => {
    setSyncLogs((prev) => [{ id: `${Date.now()}_${Math.random()}`, tag, msg }, ...prev].slice(0, 14));
  };

  const applyHometown = () => {
    const match = resolveHometownOrPin(pinQuery);
    if (!match) {
      toast('Enter any Indian city (Ahmedabad, Madurai, Hyderabad) or 6-digit PIN');
      return;
    }
    setTargetLang(match.lang, match.label);
    pushSyncLog('Q-Translate AI', `HUD output switched to ${match.label} (${match.lang.toUpperCase()})`);
    toast(`Smart AI Frame language updated: ${match.label}`);
  };

  return (
    <div className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <span
            className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-[0.12em]"
            style={{ color: 'var(--brand-saffron)' }}
          >
            <Glasses className="h-4 w-4" /> Quantum Mind Network · Smart AI Frame™ v2.4
          </span>
          <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            Q-Translate AI™ · Q-Vision AI™ · Q-AR Nexus™
          </h1>
          <p className="mt-2 max-w-2xl text-sm" style={{ color: 'var(--ink-secondary)' }}>
            Sovereign multimodal AR eyewear software powered 100% by VaaniSetu own models across 22 Indian languages + English—zero cloud proxies, zero AGPL detectors, zero bytes stored on disk.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href="https://www.quantummindnetwork.com/products/smart-glass/"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-full border px-4 py-2 text-xs font-bold no-underline"
            style={{
              backgroundColor: 'var(--bg-surface-solid)',
              borderColor: 'var(--border-strong)',
              color: 'var(--ink-primary)',
            }}
          >
            <Sparkles className="h-3.5 w-3.5" style={{ color: 'var(--brand-saffron)' }} />
            QMN Hardware Spec ↗
          </a>
          <span
            className="font-mono-tabular inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-bold"
            style={{ backgroundColor: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
          >
            <ShieldCheck className="h-3.5 w-3.5" /> 0 AGPL · NVIDIA Orin / Xavier NX Ready
          </span>
        </div>
      </div>

      {/* Hometown / PIN (with Grouped City Presets) · Output Language · Bridge Sync */}
      <div className="vs-card mb-6 grid items-start gap-4 p-4 md:grid-cols-3">
        <div>
          <label className="mb-1 flex items-center gap-1 text-[11px] font-bold uppercase" style={{ color: 'var(--ink-muted)' }}>
            <MapPin className="h-3.5 w-3.5" /> Hometown / PIN
          </label>
          <div className="flex gap-2">
            <input
              type="text"
              value={pinQuery}
              onChange={(e) => setPinQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') applyHometown();
              }}
              aria-label="Smart Frame Hometown or PIN"
              className="vs-input text-xs"
            />
            <button
              type="button"
              onClick={applyHometown}
              className="rounded-xl px-3.5 text-xs font-bold text-white"
              style={{ backgroundColor: 'var(--brand-saffron)' }}
            >
              Set
            </button>
          </div>
          <div data-testid="smart-frame-city-presets" className="mt-2 flex flex-wrap gap-1.5">
            {HOMETOWN_PRESETS.slice(0, 4).map((preset) => (
              <button
                key={preset.city}
                type="button"
                onClick={() => {
                  setPinQuery(preset.city);
                  setTargetLang(preset.lang, preset.city);
                  setAnalysis(null);
                }}
                className="rounded-full border px-2.5 py-0.5 text-[11px] font-semibold"
                style={{
                  backgroundColor: 'var(--bg-subtle)',
                  borderColor: 'var(--border-hairline)',
                  color: 'var(--ink-secondary)',
                }}
              >
                {preset.city}
              </button>
            ))}
          </div>
        </div>

        <div>
          <label className="mb-1 block text-[11px] font-bold uppercase" style={{ color: 'var(--ink-muted)' }}>
            AR Output Language · {formatLanguageDisplayName(tgtMeta)}
          </label>
          <select
            aria-label="Smart Frame target language"
            value={targetLang}
            onChange={(e) => {
              const code = e.target.value;
              const match = HOMETOWN_PRESETS.find((h) => h.lang === code);
              setTargetLang(code, match?.city ?? code.toUpperCase());
              setAnalysis(null);
            }}
            className="vs-select text-xs font-semibold"
          >
            {LANGUAGES_23.map((lang) => (
              <option key={lang.code} value={lang.code}>
                {formatLanguageDisplayName(lang)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-[11px] font-bold uppercase" style={{ color: 'var(--ink-muted)' }}>
            Optional Bridge Room Sync (VS-XXXX)
          </label>
          <input
            type="text"
            value={bridgeRoomCode}
            onChange={(e) => setBridgeRoomCode(e.target.value.toUpperCase().slice(0, 7))}
            placeholder="e.g. VS-K9CN"
            aria-label="Bridge room code for AR glass captions"
            className="vs-input font-mono-tabular text-xs"
          />
        </div>
      </div>

      <div className="mb-8 grid gap-6 lg:grid-cols-[1.45fr_0.55fr]">
        <ArHudViewport
          scenario={activeScenario}
          onSelectScenario={(id) => {
            setScenarioId(id);
            setAnalysis(null);
          }}
          targetLang={targetLang}
          bridgeRoomCode={bridgeRoomCode}
          analysis={analysis}
          analyzing={false}
          onAnalysisResult={(res) => setAnalysis(res)}
          onPushSyncLog={pushSyncLog}
        />
        <SmartFrameMeshSidebar
          scenario={activeScenario}
          targetLang={targetLang}
          analysis={analysis}
          syncLogs={syncLogs}
          onPushSyncLog={pushSyncLog}
        />
      </div>

      <div className="mb-8 grid gap-5 md:grid-cols-3">
        {PILLARS.map(({ name, tag, summary, Icon, accent }) => (
          <div key={name} className="vs-card p-6">
            <span className="font-mono-tabular inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-[11px] font-bold" style={{ backgroundColor: 'var(--bg-subtle)', color: accent }}>
              <Icon className="h-3.5 w-3.5" /> {tag}
            </span>
            <h2 className="mt-3 text-xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>{name}</h2>
            <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>{summary}</p>
          </div>
        ))}
      </div>

      <div>
        <div className="mb-4">
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>Interactive 6-Scenario POV Library</span>
          <h2 className="font-display mt-1 text-2xl sm:text-3xl" style={{ color: 'var(--ink-primary)' }}>
            One Multimodal Core Across Enterprise &amp; Civic Bharat
          </h2>
        </div>
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {SMART_FRAME_SCENARIOS.map((sc) => (
            <button
              key={sc.id}
              type="button"
              onClick={() => {
                setScenarioId(sc.id);
                setAnalysis(null);
                setTargetLang(sc.defaultLang, sc.hometownHint);
                window.scrollTo({ top: 140, behavior: 'smooth' });
              }}
              className="vs-card vs-card-hover flex flex-col items-start justify-between p-5 text-left"
              style={{ borderColor: sc.id === scenarioId ? 'var(--brand-saffron)' : 'var(--border-hairline)' }}
            >
              <div>
                <span className="font-mono-tabular rounded-md px-2 py-0.5 text-[10px] font-bold" style={{ backgroundColor: 'var(--bg-subtle)', color: sc.backdropAccent }}>{sc.badge}</span>
                <h3 className="mt-2.5 text-base font-extrabold" style={{ color: 'var(--ink-primary)' }}>{sc.title}</h3>
                <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--ink-muted)' }}>{sc.subtitle}</p>
              </div>
              <span className="mt-4 text-xs font-bold" style={{ color: 'var(--brand-saffron)' }}>Load Into Live AR HUD →</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
};
