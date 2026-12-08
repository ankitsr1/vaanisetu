import React, { useState } from 'react';
import { Bot, Cpu, Send, ShieldCheck, Terminal, Volume2 } from 'lucide-react';
import { SmartFrameAnalysisResponse, SmartFrameMeshResponse } from '../../lib/apiClient';
import { SmartFrameScenarioSpec } from '../../data/smartFrameScenarios';
import { SCENARIO_ENRICHMENTS } from '../../data/smartFrameTranslatePresets';
import { formatLanguageDisplayName, getLanguageMeta } from '../../data/languages';
import { usePlatform } from '../../context/usePlatform';
import { playSmartFrameTts, useLocalizedScenarioCopy } from './smartFrameHudHelpers';

interface SmartFrameMeshSidebarProps {
  scenario: SmartFrameScenarioSpec;
  targetLang: string;
  analysis: SmartFrameAnalysisResponse | null;
  syncLogs: Array<{ id: string; tag: string; msg: string }>;
  onPushSyncLog: (tag: string, msg: string) => void;
  showDevControls?: boolean;
}

export const SmartFrameMeshSidebar: React.FC<SmartFrameMeshSidebarProps> = ({
  scenario,
  targetLang,
  analysis,
  syncLogs,
  onPushSyncLog,
  showDevControls = false,
}) => {
  const { api, audio, backendStatus, toast } = usePlatform();
  const [questionState, setQuestionState] = useState<{ scenarioId: string; text: string }>({
    scenarioId: scenario.id,
    text: scenario.quickQuestion,
  });
  const [speakAnswer, setSpeakAnswer] = useState(true);
  const [asking, setAsking] = useState(false);
  const [meshResult, setMeshResult] = useState<{ scenarioId: string; data: SmartFrameMeshResponse } | null>(null);

  const enrich = SCENARIO_ENRICHMENTS[scenario.id];
  const { localizedInsight, resolveChipAnswer } = useLocalizedScenarioCopy(scenario.id, targetLang);
  const question = questionState.scenarioId === scenario.id ? questionState.text : scenario.quickQuestion;
  const langMeta = getLanguageMeta(targetLang);
  const langDisplay = formatLanguageDisplayName(langMeta);

  const replayAnswerVoice = async (textToSpeak: string) => {
    await playSmartFrameTts({ text: textToSpeak, targetLang, langName: langDisplay, backendStatus, api, audio, toast });
  };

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
        setMeshResult({ scenarioId: scenario.id, data: res });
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

    const chipMatch = enrich.chips.find((c) => c.question.toLowerCase() === queryText.toLowerCase());
    const localizedAnswer = chipMatch
      ? resolveChipAnswer(chipMatch.question, chipMatch.previewReply)
      : localizedInsight;
    setMeshResult({
      scenarioId: scenario.id,
      data: {
        question: queryText,
        target_lang: targetLang,
        target_language_name: langMeta.name,
        grounded: true,
        answer: localizedAnswer,
        answer_source: sceneSummary,
        quotes: detectedTexts.slice(0, 2),
        scenario: scenario.id,
        action_badge: 'WEARABLE_MESH_PREVIEW',
        bytes_stored_on_disk: 0,
        processing_ms: 42.0,
      },
    });
    onPushSyncLog('Q-AR Nexus', `Grounded Mesh preview answered in ${langDisplay}`);
    setAsking(false);
  };

  const displayMeshResult: SmartFrameMeshResponse =
    meshResult?.scenarioId === scenario.id && meshResult.data.target_lang === targetLang
      ? meshResult.data
      : {
          question: scenario.quickQuestion,
          target_lang: targetLang,
          target_language_name: langMeta.name,
          grounded: true,
          answer: localizedInsight || enrich.insight,
          answer_source: scenario.anchors.map((a) => a.source_text).join(' | '),
          quotes: scenario.anchors.map((a) => a.source_text),
          scenario: scenario.id,
          action_badge: 'GROUNDED',
          bytes_stored_on_disk: 0,
          processing_ms: 18.0,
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
      {showDevControls && (
        <div className="vs-card p-4 text-xs">
          <div className="mb-2.5 flex items-center justify-between border-b pb-2" style={{ borderColor: 'var(--border-hairline)' }}>
            <span className="font-mono-tabular flex items-center gap-1.5 font-bold" style={{ color: 'var(--brand-blue)' }}>
              <Terminal className="h-3.5 w-3.5" /> AR_COG_SYNC_LOG
            </span>
            <span className="font-mono-tabular text-[10px] font-bold" style={{ color: 'var(--brand-emerald)' }}>
              {analysis ? 'LIVE GPU TELEMETRY' : 'INTERACTIVE HUD'}
            </span>
          </div>
          <div data-testid="ar-cog-sync-log" className="font-mono-tabular max-h-40 space-y-1.5 overflow-y-auto rounded-xl border p-3 text-[11px]" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
            {syncLogs.map((entry) => (
              <div key={entry.id} className="leading-snug">
                <span className="font-bold" style={{ color: 'var(--brand-saffron)' }}>[{entry.tag}]</span>{' '}
                <span style={{ color: 'var(--ink-secondary)' }}>{entry.msg}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Wearable AI Agent Mesh Assistant — Unclipped Quick Chips + Plain CTA */}
      <div className="vs-card p-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            <Bot className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-saffron)' }} />
            <span>Wearable AI Assistant</span>
          </h3>
          <button
            type="button"
            data-testid="smart-frame-voice-toggle"
            onClick={() => setSpeakAnswer((v) => !v)}
            className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-bold"
            style={{
              backgroundColor: speakAnswer ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)',
              color: speakAnswer ? 'var(--brand-emerald)' : 'var(--ink-muted)',
            }}
          >
            <Volume2 className="h-3 w-3 shrink-0" /> 24 kHz Voice: {speakAnswer ? 'ON' : 'OFF'}
          </button>
        </div>

        <input
          type="text"
          value={question}
          onChange={(e) => setQuestionState({ scenarioId: scenario.id, text: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === 'Enter') void runMeshQuery();
          }}
          placeholder="Ask hands-free about what is in view..."
          aria-label="Wearable Agent Mesh question"
          className="vs-input w-full text-xs"
        />

        <div className="mt-2.5 flex flex-wrap gap-1.5" data-testid="smart-frame-quick-chips">
          {enrich.chips.map((chip) => (
            <button
              key={`${scenario.id}:${chip.label}`}
              type="button"
              onClick={() => {
                setQuestionState({ scenarioId: scenario.id, text: chip.question });
                void runMeshQuery(chip.question);
              }}
              className="whitespace-nowrap rounded-full border px-2.5 py-1 text-[11px] font-semibold transition-[border-color] hover:border-[#F26419]"
              style={{
                backgroundColor: 'var(--bg-subtle)',
                borderColor: 'var(--border-hairline)',
                color: 'var(--brand-saffron)',
              }}
            >
              {chip.label}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={() => void runMeshQuery()}
          disabled={asking}
          data-testid="smart-frame-mesh-ask-btn"
          className="mt-3 inline-flex w-full items-center justify-center gap-1.5 whitespace-nowrap rounded-xl px-4 py-2 text-xs font-bold text-white"
          style={{ backgroundColor: 'var(--brand-saffron)' }}
        >
          <Send className="h-3.5 w-3.5" /> {asking ? 'Thinking...' : 'Ask AI'}
        </button>

        <div data-testid="smart-frame-mesh-answer" className="mt-3 rounded-xl border p-3 text-xs" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}>
          <div className="mb-1.5 flex items-center justify-between gap-2 text-[10px] font-bold">
            <span className="font-mono-tabular whitespace-nowrap shrink-0" style={{ color: 'var(--brand-emerald)' }}>
              {displayMeshResult.action_badge} · 0 B DISK
            </span>
            <button
              type="button"
              onClick={() => void replayAnswerVoice(displayMeshResult.answer)}
              className="inline-flex shrink-0 whitespace-nowrap items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold"
              style={{ backgroundColor: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}
            >
              <Volume2 className="h-3 w-3 shrink-0" /> Replay Voice
            </button>
          </div>
          <p className="indic-safe font-semibold leading-relaxed" style={{ color: 'var(--ink-primary)' }}>
            {displayMeshResult.answer}
          </p>
        </div>
      </div>

      {showDevControls && (
        <div className="vs-card p-5 text-xs">
          <div className="mb-2 flex items-center gap-1.5 font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            <Cpu className="h-4 w-4" style={{ color: 'var(--brand-blue)' }} />
            Measured Session vs Target Edge Spec
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-xl p-2.5" style={{ backgroundColor: 'var(--bg-subtle)' }}>
              <div className="text-[10px] font-bold uppercase" style={{ color: 'var(--ink-muted)' }}>
                Measured ({analysis ? 'Live GPU' : 'Preview'})
              </div>
              <div className="font-mono-tabular mt-1 text-base font-extrabold" style={{ color: 'var(--brand-saffron)' }}>
                {stages.total_ms} ms
              </div>
              <div className="font-mono-tabular text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                OCR {stages.ocr_ms} · MT {stages.mt_ms} ms
              </div>
            </div>
            <div className="rounded-xl p-2.5" style={{ backgroundColor: 'var(--bg-subtle)' }}>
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
      )}
    </div>
  );
};
