import React, { useState } from 'react';
import { Bot, Cpu, Send, ShieldCheck, Terminal, Volume2 } from 'lucide-react';
import { SmartFrameAnalysisResponse, SmartFrameMeshResponse } from '../../lib/apiClient';
import { SmartFrameScenarioSpec } from '../../data/smartFrameScenarios';
import { getLanguageMeta } from '../../data/languages';
import { usePlatform } from '../../context/usePlatform';

interface SmartFrameMeshSidebarProps {
  scenario: SmartFrameScenarioSpec;
  targetLang: string;
  analysis: SmartFrameAnalysisResponse | null;
  syncLogs: Array<{ id: string; tag: string; msg: string }>;
  onPushSyncLog: (tag: string, msg: string) => void;
}

export const SmartFrameMeshSidebar: React.FC<SmartFrameMeshSidebarProps> = ({
  scenario,
  targetLang,
  analysis,
  syncLogs,
  onPushSyncLog,
}) => {
  const { api, audio, backendStatus, toast } = usePlatform();
  const [questionState, setQuestionState] = useState<{ scenarioId: string; text: string }>({
    scenarioId: scenario.id,
    text: scenario.quickQuestion,
  });
  const [speakAnswer, setSpeakAnswer] = useState(true);
  const [asking, setAsking] = useState(false);
  const [meshResult, setMeshResult] = useState<SmartFrameMeshResponse | null>(null);

  const question = questionState.scenarioId === scenario.id ? questionState.text : scenario.quickQuestion;
  const langMeta = getLanguageMeta(targetLang);

  const runMeshQuery = async (customQ?: string) => {
    const queryText = (customQ ?? question).trim();
    if (!queryText) return;
    setAsking(true);
    audio.ensureContext();

    const detectedTexts =
      analysis?.ocr_anchors.map((a) => a.source_text) ?? scenario.anchors.map((a) => a.source_text);
    const objLabels = (analysis?.objects ?? scenario.detectedObjects).map((o) => o.label);
    const sceneSummary = analysis?.scene_summary || detectedTexts.join(' | ');

    if (backendStatus === 'live') {
      try {
        const res = await api.askSmartFrameMesh({
          question: queryText,
          target_lang: targetLang,
          scenario: scenario.id,
          scene_summary: sceneSummary,
          detected_texts: detectedTexts,
          objects: objLabels,
          speak_answer: speakAnswer,
        });
        setMeshResult(res);
        onPushSyncLog('Q-AR Nexus', `Wearable Mesh [${res.action_badge}] (${res.processing_ms} ms)`);
        if (speakAnswer && res.audio_wav_b64) {
          audio.playBase64Wav(res.audio_wav_b64);
        }
        setAsking(false);
        return;
      } catch (err) {
        toast(err instanceof Error ? err.message : 'Mesh query fell back to interactive preview.');
      }
    }

    const fallbackTx =
      scenario.anchors[0]?.translations[targetLang] ??
      scenario.anchors[0]?.translations.hi ??
      scenario.anchors[0]?.source_text ??
      sceneSummary;
    setMeshResult({
      question: queryText,
      target_lang: targetLang,
      target_language_name: langMeta.name,
      grounded: true,
      answer: `${fallbackTx} · (${scenario.badge})`,
      answer_source: sceneSummary,
      quotes: detectedTexts.slice(0, 2),
      scenario: scenario.id,
      action_badge: 'WEARABLE_MESH_PREVIEW',
      bytes_stored_on_disk: 0,
      processing_ms: 42.0,
    });
    onPushSyncLog('Q-AR Nexus', `Grounded Mesh preview answered in ${langMeta.name}`);
    setAsking(false);
  };

  const stages = analysis?.stage_ms ?? {
    preprocess_ms: 4.2,
    detect_ms: 8.6,
    ocr_ms: 48.0,
    mt_ms: 36.0,
    total_ms: 96.8,
  };

  return (
    <div className="flex flex-col gap-4">
      {/* AR_COG_SYNC_LOG Console */}
      <div className="rounded-2xl border border-slate-700/70 bg-[#070b18] p-4 text-xs text-slate-200 shadow-lg">
        <div className="mb-2 flex items-center justify-between border-b border-slate-800 pb-2">
          <span className="font-mono-tabular flex items-center gap-1.5 font-bold text-cyan-300">
            <Terminal className="h-3.5 w-3.5" /> AR_COG_SYNC_LOG
          </span>
          <span className="font-mono-tabular text-[10px] text-emerald-400">
            {analysis ? 'LIVE RTX TELEMETRY' : 'INTERACTIVE HUD'}
          </span>
        </div>
        <div
          data-testid="ar-cog-sync-log"
          className="font-mono-tabular max-h-40 space-y-1.5 overflow-y-auto text-[11px]"
        >
          {syncLogs.map((entry) => (
            <div key={entry.id} className="leading-snug">
              <span className="text-amber-400">[{entry.tag}]</span>{' '}
              <span className="text-slate-300">{entry.msg}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Wearable AI Agent Mesh Assistant */}
      <div className="vs-card p-5">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="flex items-center gap-2 text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            <Bot className="h-4 w-4" style={{ color: 'var(--brand-saffron)' }} />
            Wearable AI Agent Mesh
          </h3>
          <button
            type="button"
            onClick={() => setSpeakAnswer((v) => !v)}
            className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold"
            style={{
              background: speakAnswer ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)',
              color: speakAnswer ? 'var(--brand-emerald)' : 'var(--ink-muted)',
            }}
          >
            <Volume2 className="h-3 w-3" /> 24 kHz Voice: {speakAnswer ? 'ON' : 'OFF'}
          </button>
        </div>

        <button
          type="button"
          onClick={() => {
            setQuestionState({ scenarioId: scenario.id, text: scenario.quickQuestion });
            void runMeshQuery(scenario.quickQuestion);
          }}
          className="mb-2.5 w-full rounded-xl border px-3 py-1.5 text-left text-xs font-semibold transition-[transform,border-color,box-shadow,opacity] hover:opacity-90"
          style={{
            backgroundColor: 'var(--bg-subtle)',
            borderColor: 'var(--border-hairline)',
            color: 'var(--brand-saffron)',
          }}
        >
          Quick Ask: “{scenario.quickQuestion}”
        </button>

        <div className="flex gap-2">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestionState({ scenarioId: scenario.id, text: e.target.value })}
            placeholder="Ask hands-free question about active FOV..."
            aria-label="Wearable Agent Mesh question"
            className="vs-input text-xs"
          />
          <button
            type="button"
            onClick={() => void runMeshQuery()}
            disabled={asking}
            data-testid="smart-frame-mesh-ask-btn"
            className="inline-flex shrink-0 items-center gap-1 rounded-xl px-3.5 text-xs font-bold text-white"
            style={{ background: 'var(--brand-saffron)' }}
          >
            <Send className="h-3.5 w-3.5" /> {asking ? '...' : 'Ask'}
          </button>
        </div>

        {meshResult && (
          <div
            data-testid="smart-frame-mesh-answer"
            className="mt-3 rounded-xl border p-3 text-xs"
            style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
          >
            <div className="mb-1 flex items-center justify-between text-[10px] font-bold">
              <span className="font-mono-tabular" style={{ color: 'var(--brand-emerald)' }}>
                {meshResult.action_badge} · 0 B DISK
              </span>
              <span className="font-mono-tabular" style={{ color: 'var(--ink-muted)' }}>
                {meshResult.processing_ms} ms
              </span>
            </div>
            <p className="indic-safe font-semibold" style={{ color: 'var(--ink-primary)' }}>
              {meshResult.answer}
            </p>
          </div>
        )}
      </div>

      {/* Measured Live Latency vs Edge NPU Hardware Spec */}
      <div className="vs-card p-5 text-xs">
        <div className="mb-2 flex items-center gap-1.5 font-extrabold" style={{ color: 'var(--ink-primary)' }}>
          <Cpu className="h-4 w-4" style={{ color: 'var(--brand-blue)' }} />
          Measured Session vs Target Edge Spec
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div className="rounded-xl p-2.5" style={{ background: 'var(--bg-subtle)' }}>
            <div className="text-[10px] font-bold uppercase" style={{ color: 'var(--ink-muted)' }}>
              Measured ({analysis ? 'Live RTX' : 'Preview'})
            </div>
            <div className="font-mono-tabular mt-1 text-base font-extrabold" style={{ color: 'var(--brand-saffron)' }}>
              {stages.total_ms} ms
            </div>
            <div className="font-mono-tabular text-[10px]" style={{ color: 'var(--ink-muted)' }}>
              OCR {stages.ocr_ms} · MT {stages.mt_ms} ms
            </div>
          </div>
          <div className="rounded-xl p-2.5" style={{ background: 'var(--bg-subtle)' }}>
            <div className="text-[10px] font-bold uppercase" style={{ color: 'var(--ink-muted)' }}>
              Edge Target (Orin / NX)
            </div>
            <div className="font-mono-tabular mt-1 text-base font-extrabold" style={{ color: 'var(--brand-emerald)' }}>
              &lt; 100 ms
            </div>
            <div className="font-mono-tabular text-[10px]" style={{ color: 'var(--ink-muted)' }}>
              Apache-2.0 · 0 AGPL Code
            </div>
          </div>
        </div>
        <div className="mt-2.5 flex items-center gap-1.5 text-[11px]" style={{ color: 'var(--ink-muted)' }}>
          <ShieldCheck className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
          Measured latencies reflect active session; Orin/Xavier NX figures denote hardware architecture targets.
        </div>
      </div>
    </div>
  );
};
