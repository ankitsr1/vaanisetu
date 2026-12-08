import React, { useState } from 'react';
import { AudioLines, Camera, Eye, Layers, MessageSquare, Mic, SlidersHorizontal, Sparkles } from 'lucide-react';
import { SMART_FRAME_SCENARIOS, SmartFrameScenarioId } from '../../data/smartFrameScenarios';

export type SmartFramePillar = 'q-translate' | 'q-vision' | 'q-ar-nexus';

interface SmartFramePillarTabsProps {
  activePillar: SmartFramePillar;
  onSelectPillar: (pillar: SmartFramePillar) => void;
  showDevControls: boolean;
  onToggleDevControls: () => void;
}

const PILLARS: Array<{
  id: SmartFramePillar;
  step: string;
  title: string;
  badge: string;
  summary: string;
  features: [string, string, string];
  Icon: React.FC<{ className?: string }>;
}> = [
  {
    id: 'q-translate',
    step: 'Pillar 1',
    title: 'Q-Translate AI™',
    badge: 'SUB-SECOND STREAM · 22 LANGS',
    summary:
      'Speak in any Indian language or English — get noise-robust auto-detection, live subtitles, and 24 kHz translated speech.',
    features: ['Noise-Robust Capture', 'Dynamic Language Detection', 'Semantic Alignment'],
    Icon: AudioLines,
  },
  {
    id: 'q-vision',
    step: 'Pillar 2',
    title: 'Q-Vision AI™',
    badge: 'CONTEXTUAL OCR · 0 AGPL',
    summary:
      'Point your camera or upload any photo — detect objects, read signage or prescriptions, mask PII, and hear translated text.',
    features: ['Contextual Grounding', 'Lightweight Edge Inference', 'Fast Edge OCR'],
    Icon: Eye,
  },
  {
    id: 'q-ar-nexus',
    step: 'Pillar 3',
    title: 'Q-AR Nexus™',
    badge: '60 FPS HUD · AGENT MESH',
    summary:
      'Combine live speech subtitles, spatial AR object anchors, navigation cues, and a voice AI assistant inside one glass view.',
    features: ['Sub-Latency Sync', 'Spatial Decision Support', 'Wearable AI Agent Mesh'],
    Icon: Layers,
  },
];

export const SmartFramePillarTabs: React.FC<SmartFramePillarTabsProps> = ({
  activePillar,
  onSelectPillar,
  showDevControls,
  onToggleDevControls,
}) => {
  const [showQuickGuide, setShowQuickGuide] = useState(true);
  const current = PILLARS.find((p) => p.id === activePillar) ?? PILLARS[0];

  return (
    <div className="mb-6 space-y-4">
      <div
        role="tablist"
        aria-label="Smart AI Frame Cognitive Pillars"
        className="grid grid-cols-1 gap-3 md:grid-cols-3"
      >
        {PILLARS.map((pillar) => {
          const { Icon } = pillar;
          const isActive = pillar.id === activePillar;
          return (
            <button
              key={pillar.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              data-testid={`pillar-tab-${pillar.id}`}
              onClick={() => onSelectPillar(pillar.id)}
              className={`min-w-0 rounded-2xl border p-4 text-left transition-[transform,border-color,box-shadow] duration-150 ${
                isActive ? 'shadow-md ring-2 ring-[#F26419]/25' : 'hover:-translate-y-0.5'
              }`}
              style={{
                backgroundColor: isActive ? 'var(--bg-surface)' : 'var(--bg-subtle)',
                borderColor: isActive ? 'var(--brand-saffron)' : 'var(--border-hairline)',
              }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span
                  className="font-mono-tabular inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-bold"
                  style={{ backgroundColor: 'var(--brand-saffron-soft)', color: 'var(--brand-saffron)' }}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {pillar.badge}
                </span>
                <span className="text-[11px] font-bold uppercase tracking-wider" style={{ color: 'var(--ink-muted)' }}>
                  {pillar.step}
                </span>
              </div>
              <h2 className="mt-2.5 text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                {pillar.title}
              </h2>
              <p className="mt-1 text-xs leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
                {pillar.summary}
              </p>
              <ul className="mt-3 flex flex-wrap gap-1.5">
                {pillar.features.map((feat) => (
                  <li
                    key={feat}
                    className="rounded-md border px-2 py-0.5 text-[11px] font-semibold"
                    style={{
                      backgroundColor: 'var(--bg-surface)',
                      borderColor: 'var(--border-hairline)',
                      color: 'var(--ink-secondary)',
                    }}
                  >
                    ✓ {feat}
                  </li>
                ))}
              </ul>
            </button>
          );
        })}
      </div>

      <div
        className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-hairline)' }}
      >
        <div className="flex flex-wrap items-center gap-2 text-xs font-semibold" style={{ color: 'var(--ink-secondary)' }}>
          <span
            className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-bold"
            style={{ backgroundColor: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
          >
            <Sparkles className="h-3.5 w-3.5" />
            Active: {current.title}
          </span>
          {showQuickGuide && (
            <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--ink-muted)' }}>
              {activePillar === 'q-translate' && (
                <>
                  <Mic className="h-3.5 w-3.5" style={{ color: 'var(--brand-saffron)' }} />
                  1. Pick language → 2. Tap Speak or Demo → 3. Hear 24 kHz voice
                </>
              )}
              {activePillar === 'q-vision' && (
                <>
                  <Camera className="h-3.5 w-3.5" style={{ color: 'var(--brand-saffron)' }} />
                  1. Pick camera, photo, or scene → 2. Scan &amp; Translate → 3. Tap any sign to hear it
                </>
              )}
              {activePillar === 'q-ar-nexus' && (
                <>
                  <MessageSquare className="h-3.5 w-3.5" style={{ color: 'var(--brand-saffron)' }} />
                  1. Pick wearable scene → 2. Scan What’s In View → 3. Ask AI about what you see
                </>
              )}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowQuickGuide((v) => !v)}
            className="rounded-full border px-3 py-1 text-xs font-semibold"
            style={{ borderColor: 'var(--border-hairline)', color: 'var(--ink-muted)' }}
          >
            {showQuickGuide ? 'Hide Guide' : 'Show Guide'}
          </button>
          <button
            type="button"
            data-testid="smart-frame-dev-toggle"
            onClick={onToggleDevControls}
            aria-expanded={showDevControls}
            className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-bold transition-[border-color,opacity]"
            style={{
              backgroundColor: showDevControls ? 'var(--brand-saffron-soft)' : 'var(--bg-subtle)',
              borderColor: showDevControls ? 'var(--brand-saffron)' : 'var(--border-hairline)',
              color: showDevControls ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
            }}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            {showDevControls ? 'Hide Pro / Dev Telemetry' : 'Pro / Dev Telemetry'}
          </button>
        </div>
      </div>
    </div>
  );
};

export const SmartFrameScenarioStrip: React.FC<{
  activeId: SmartFrameScenarioId;
  inactive?: boolean;
  compact?: boolean;
  onSelect: (id: SmartFrameScenarioId) => void;
}> = ({ activeId, inactive = false, compact = false, onSelect }) => (
  <div className={compact ? 'mb-3 grid grid-cols-2 gap-1.5 sm:grid-cols-3 lg:grid-cols-6' : 'mb-4 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6'}>
    {SMART_FRAME_SCENARIOS.map((sc) => {
      const active = sc.id === activeId && !inactive;
      return (
        <button
          key={sc.id}
          type="button"
          onClick={() => onSelect(sc.id)}
          className={`whitespace-nowrap rounded-xl border text-center font-bold transition-[transform,border-color,box-shadow,opacity] ${
            compact ? 'px-2 py-1.5 text-[11px]' : 'px-3 py-1.5 text-xs'
          }`}
          style={{
            backgroundColor: active ? 'var(--brand-saffron)' : 'var(--bg-subtle)',
            borderColor: active ? 'var(--brand-saffron)' : 'var(--border-hairline)',
            color: active ? '#FFFFFF' : 'var(--ink-secondary)',
          }}
        >
          {sc.shortLabel}
        </button>
      );
    })}
  </div>
);
