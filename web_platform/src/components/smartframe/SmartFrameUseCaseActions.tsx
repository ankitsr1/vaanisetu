import React from 'react';
import { Link } from 'react-router-dom';
import { PhoneCall, Volume2 } from 'lucide-react';
import { SmartFrameAnalysisResponse } from '../../lib/apiClient';

interface SmartFrameUseCaseActionsProps {
  analysis: SmartFrameAnalysisResponse | null;
  langName: string;
  onExplainAloud: (summary: string) => void;
}

export const SmartFrameUseCaseActions: React.FC<SmartFrameUseCaseActionsProps> = ({
  analysis,
  langName,
  onExplainAloud,
}) => {
  const ext = analysis?.extracted_data || {};
  const holderName = String(ext.holder_name || ext.patient_name || 'SURUCHI DAS').trim();
  const rxSummary =
    analysis?.translated_summary ||
    analysis?.clean_plain_text ||
    `Medical summary in ${langName}: Verify prescription dosage, follow-up date, and KYC holder ${holderName}.`;

  return (
    <div
      data-testid="qvision-usecase-actions"
      className="flex flex-wrap items-center gap-2 rounded-xl border p-2.5"
      style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
    >
      <Link
        to={`/products/voice-agents?prefill_name=${encodeURIComponent(holderName)}&vertical=bfsi`}
        data-testid="qvision-kyc-voice-link"
        className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[11px] font-bold text-white no-underline"
        style={{ backgroundColor: 'var(--brand-saffron)' }}
      >
        <PhoneCall className="h-3 w-3" /> Verify via Live BFSI Voice Call
      </Link>
      <button
        type="button"
        data-testid="qvision-explain-aloud-btn"
        onClick={() => onExplainAloud(rxSummary)}
        className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[11px] font-bold"
        style={{ borderColor: 'var(--brand-emerald)', color: 'var(--brand-emerald)', backgroundColor: 'var(--bg-surface)' }}
      >
        <Volume2 className="h-3 w-3" /> Explain Aloud ({langName})
      </button>
    </div>
  );
};
