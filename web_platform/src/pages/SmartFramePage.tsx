import React, { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Glasses, MapPin, ShieldCheck, Sparkles } from 'lucide-react';
import {
  HOMETOWN_PRESETS,
  LANGUAGES_23,
  formatLanguageDisplayName,
  getLanguageMeta,
  resolveHometownOrPin,
} from '../data/languages';
import { SmartFrameScenarioId, getSmartFrameScenario } from '../data/smartFrameScenarios';
import { SmartFrameAnalysisResponse } from '../lib/apiClient';
import { usePlatform } from '../context/usePlatform';
import { SmartFramePillar, SmartFramePillarTabs } from '../components/smartframe/SmartFramePillarTabs';
import { QTranslatePillarPanel } from '../components/smartframe/QTranslatePillarPanel';
import { QVisionPillarPanel } from '../components/smartframe/QVisionPillarPanel';
import { ArHudViewport } from '../components/smartframe/ArHudViewport';
import { SmartFrameMeshSidebar } from '../components/smartframe/SmartFrameMeshSidebar';

function parsePillarParam(raw: string | null): SmartFramePillar {
  if (raw === 'q-vision' || raw === 'q-ar-nexus' || raw === 'q-translate') {
    return raw;
  }
  return 'q-translate';
}

export const SmartFramePage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const { targetLang, setTargetLang, hometownLabel, toast } = usePlatform();
  const initialPillar = parsePillarParam(searchParams.get('pillar'));
  const [qVisionLangOverride, setQVisionLangOverride] = useState<string | null>(
    initialPillar === 'q-vision' ? 'en' : null,
  );
  const effectiveTargetLang = qVisionLangOverride ?? targetLang;
  const [scenarioId, setScenarioId] = useState<SmartFrameScenarioId>('industrial');
  const [pinQuery, setPinQuery] = useState(hometownLabel || 'Ahmedabad');
  const [bridgeRoomCode, setBridgeRoomCode] = useState('');
  const [showDevControls, setShowDevControls] = useState(false);
  const [analysis, setAnalysis] = useState<SmartFrameAnalysisResponse | null>(null);
  const [syncLogs, setSyncLogs] = useState<Array<{ id: string; tag: string; msg: string }>>([
    { id: 's1', tag: 'Speech Engine', msg: 'Vaani-VAD™ + Vaani-Pulse™ + Vaani-Voice™ HD standing by.' },
    { id: 's2', tag: 'Q-Vision AI', msg: 'Vaani-Vision™ Pro + Apache-2.0 edge region detector active (0 AGPL).' },
    { id: 's3', tag: 'Q-AR Nexus', msg: 'EMA SpatialAnchorTracker (32 slots) initialized · 0 B disk.' },
  ]);

  const activePillar = parsePillarParam(searchParams.get('pillar'));
  const activeScenario = getSmartFrameScenario(scenarioId);
  const tgtMeta = getLanguageMeta(effectiveTargetLang);

  const handleSelectPillar = (pillar: SmartFramePillar) => {
    const next = new URLSearchParams(searchParams);
    next.set('pillar', pillar);
    setSearchParams(next, { replace: true });
    setAnalysis(null);
  };

  const pushSyncLog = (tag: string, msg: string) => {
    setSyncLogs((prev) => [{ id: `${Date.now()}_${Math.random()}`, tag, msg }, ...prev].slice(0, 14));
  };

  const applyHometown = () => {
    const match = resolveHometownOrPin(pinQuery);
    if (!match) {
      toast('Enter any Indian city (Ahmedabad, Madurai, Hyderabad) or 6-digit PIN');
      return;
    }
    setQVisionLangOverride(null);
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
            <Glasses className="h-4 w-4" /> Quantum Mind Network · Smart AI Frame™ v2.7
          </span>
          <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            Q-Translate AI™ · Q-Vision AI™ · Q-AR Nexus™
          </h1>
          <p className="mt-2 max-w-2xl text-sm" style={{ color: 'var(--ink-secondary)' }}>
            Choose your output language once, then explore live speech translation, camera signage scanning, or the combined AR wearable assistant across 22 Indian languages + English.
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

      {/* Step 1 · Simple Shared Output Language & Optional Pro Bridge Room */}
      <div className={`vs-card mb-6 grid items-start gap-4 p-4 ${showDevControls ? 'md:grid-cols-3' : 'md:grid-cols-2'}`}>
        <div>
          <label className="mb-1 flex items-center gap-1 text-[11px] font-bold uppercase" style={{ color: 'var(--ink-muted)' }}>
            <MapPin className="h-3.5 w-3.5" /> Step 1A · Hometown / PIN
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
                  setQVisionLangOverride(null);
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
          <p className="mt-1.5 text-[11px]" style={{ color: 'var(--ink-muted)' }}>
            Picking a city or PIN updates your output language automatically.
          </p>
        </div>

        <div>
          <label className="mb-1 block text-[11px] font-bold uppercase" style={{ color: 'var(--ink-muted)' }}>
            Step 1B · Output Language · {formatLanguageDisplayName(tgtMeta)}
          </label>
          <select
            aria-label="Smart Frame target language"
            value={effectiveTargetLang}
            onChange={(e) => {
              const code = e.target.value;
              const match = HOMETOWN_PRESETS.find((h) => h.lang === code);
              setQVisionLangOverride(null);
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

        {showDevControls && (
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
        )}
      </div>

      <SmartFramePillarTabs
        activePillar={activePillar}
        onSelectPillar={handleSelectPillar}
        showDevControls={showDevControls}
        onToggleDevControls={() => setShowDevControls((v) => !v)}
      />

      {activePillar === 'q-translate' && (
        <QTranslatePillarPanel targetLang={effectiveTargetLang} showDevControls={showDevControls} />
      )}

      {activePillar === 'q-vision' && (
        <QVisionPillarPanel
          scenario={activeScenario}
          onSelectScenario={(id) => {
            setScenarioId(id);
            setAnalysis(null);
          }}
          targetLang={effectiveTargetLang}
          analysis={analysis}
          onAnalysisResult={(res) => setAnalysis(res)}
          onPushSyncLog={pushSyncLog}
          showDevControls={showDevControls}
        />
      )}

      {activePillar === 'q-ar-nexus' && (
        <div className="mb-8 grid gap-6 lg:grid-cols-[1.45fr_0.55fr]">
          <ArHudViewport
            scenario={activeScenario}
            onSelectScenario={(id) => {
              setScenarioId(id);
              setAnalysis(null);
            }}
            targetLang={effectiveTargetLang}
            bridgeRoomCode={bridgeRoomCode}
            analysis={analysis}
            analyzing={false}
            onAnalysisResult={(res) => setAnalysis(res)}
            onPushSyncLog={pushSyncLog}
            showDevControls={showDevControls}
          />
          <SmartFrameMeshSidebar
            scenario={activeScenario}
            targetLang={effectiveTargetLang}
            analysis={analysis}
            syncLogs={syncLogs}
            onPushSyncLog={pushSyncLog}
            showDevControls={showDevControls}
          />
        </div>
      )}
    </div>
  );
};
