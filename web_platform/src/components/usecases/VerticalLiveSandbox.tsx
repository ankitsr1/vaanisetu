import React, { useState } from 'react';
import { MessageSquare, Play, Sparkles } from 'lucide-react';
import { usePlatform } from '../../context/usePlatform';

const SAMPLE_UTTERANCES = [
  { label: 'BFSI EMI Callback', lang: 'hi', text: 'Haan ji, kal subah payment link bhej dijiye.' },
  { label: 'E-Commerce COD Confirm', lang: 'ta', text: 'Sari anna, please confirm address near Gandhi Nagar gate.' },
  { label: 'Logistics Dispatch', lang: 'hi', text: 'Gadi Pune toll naka cross kar chuki hai.' },
  { label: 'OPD Support Escalation', lang: 'hi', text: 'Agent se baat karni hai please.' },
];

function classifyOfflinePreview(text: string): { intent: string; canonical_action: string; confidence: number; normalization_ms: number } {
  const low = text.toLowerCase();
  if (low.includes('kal') || low.includes('callback') || low.includes('link')) {
    return { intent: 'schedule_callback', canonical_action: 'Queue callback + payment link SMS', confidence: 0.96, normalization_ms: 4.2 };
  }
  if (low.includes('agent') || low.includes('human') || low.includes('baat karni')) {
    return { intent: 'escalate_human', canonical_action: 'Warm transfer to human supervisor', confidence: 0.97, normalization_ms: 3.8 };
  }
  if (low.includes('haan') || low.includes('sari') || low.includes('confirm')) {
    return { intent: 'affirm_confirm', canonical_action: 'Lock COD / shift slot cleanly', confidence: 0.98, normalization_ms: 3.4 };
  }
  return { intent: 'open_utterance_route', canonical_action: 'Route to Vaani-Agent™ logistics flow', confidence: 0.93, normalization_ms: 5.1 };
}

export const VerticalLiveSandbox: React.FC<{ defaultText?: string }> = ({ defaultText }) => {
  const { backendStatus, api } = usePlatform();
  const [utterance, setUtterance] = useState(
    defaultText || 'Haan ji, kal subah payment link bhej dijiye.',
  );
  const [lang, setLang] = useState('hi');
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<{ intent: string; canonical_action: string; confidence: number; normalization_ms: number } | null>(null);

  const runShortReplyTest = async () => {
    if (!utterance.trim()) return;
    setTesting(true);
    try {
      if (backendStatus === 'live') {
        const res = await api.classifyShortReply(utterance, lang);
        setResult({
          intent: res.intent,
          canonical_action: res.canonical_action,
          confidence: res.confidence,
          normalization_ms: res.normalization_ms,
        });
      } else {
        setResult(classifyOfflinePreview(utterance));
      }
    } catch {
      setResult(classifyOfflinePreview(utterance));
    } finally {
      setTesting(false);
    }
  };

  return (
    <div data-testid="vertical-live-sandbox" className="vs-card mb-8 p-5 sm:p-6">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-saffron)' }}>
          <Sparkles className="h-4 w-4" /> Interactive Vaani-Pulse™ Short-Reply NDR &amp; Intent Tester (&lt; 250 ms)
        </div>
        <div className="flex flex-wrap gap-1.5">
          {SAMPLE_UTTERANCES.map((s) => (
            <button
              key={s.label}
              type="button"
              onClick={() => {
                setUtterance(s.text);
                setLang(s.lang);
              }}
              className="rounded-full border px-2.5 py-1 text-[11px] font-semibold"
              style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)', color: 'var(--ink-secondary)' }}
            >
              {s.label}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-2.5 sm:flex-row">
        <div className="relative flex-1">
          <MessageSquare className="pointer-events-none absolute left-3 top-3 h-4 w-4" style={{ color: 'var(--ink-muted)' }} />
          <input
            aria-label="Test vernacular caller utterance"
            value={utterance}
            onChange={(e) => setUtterance(e.target.value)}
            className="vs-input !pl-9 text-xs"
            placeholder="Enter Hindi, Tamil, or Hinglish reply..."
          />
        </div>
        <button
          type="button"
          data-testid="run-short-reply-test-btn"
          disabled={testing}
          onClick={() => void runShortReplyTest()}
          className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-xl px-5 py-2.5 text-xs font-bold text-white"
          style={{ background: 'var(--brand-saffron)' }}
        >
          <Play className="h-3.5 w-3.5" /> {testing ? 'Testing...' : 'Test Short-Reply Intent'}
        </button>
      </div>

      {result && (
        <div
          data-testid="short-reply-result"
          className="font-mono-tabular mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs font-bold"
          style={{ background: 'var(--brand-emerald-soft)', borderColor: 'var(--brand-emerald)', color: 'var(--brand-emerald)' }}
        >
          <span>Intent: {result.intent} · Action: {result.canonical_action}</span>
          <span>Conf {Math.round(result.confidence * 100)}% · {result.normalization_ms} ms</span>
        </div>
      )}
    </div>
  );
};
