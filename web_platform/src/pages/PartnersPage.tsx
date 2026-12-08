import React, { useState } from 'react';
import { Award, Building2, CheckCircle2, Handshake, ShieldCheck } from 'lucide-react';
import { usePlatform } from '../context/usePlatform';

const PARTNER_TIERS = [
  {
    id: 'certified',
    name: 'Certified Studio Partner',
    margin: '32% Margin',
    wholesale: '₹0.65 / min wholesale',
    perks: ['Co-branded 22-language Voice + Document portals', 'Standard Exotel/Plivo/Twilio SIP connectors', 'Self-serve TRAI DND & DPDP audit logs'],
  },
  {
    id: 'growth',
    name: 'Growth Solutions Partner',
    margin: '38% Margin',
    wholesale: '₹0.52 / min wholesale',
    perks: ['Full White-Label domain & custom voice personas', 'AI Agent Monitoring + Auto-Fix console', 'Dedicated solution architect onboarding'],
  },
  {
    id: 'enterprise',
    name: 'Sovereign Enterprise Partner',
    margin: '48% Margin',
    wholesale: '₹0.42 / min or Flat VPC Node',
    perks: ['Air-gapped On-Premises GPU VPC bundle', 'Zero-COGS Airplane-Mode Android & iOS SDK', 'Custom Smart AI Frame™ enterprise deployment'],
  },
];

export const PartnersPage: React.FC = () => {
  const { backendStatus, api, toast } = usePlatform();
  const [monthlyMinutes, setMonthlyMinutes] = useState(120_000);
  const [deploymentMode, setDeploymentMode] = useState<'white_label_cloud' | 'on_prem_l4'>('white_label_cloud');
  const [companyName, setCompanyName] = useState('');
  const [contactName, setContactName] = useState('');
  const [workEmail, setWorkEmail] = useState('');
  const [primaryVertical, setPrimaryVertical] = useState('bfsi');
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submittedQuote, setSubmittedQuote] = useState<string | null>(null);

  const marginPct = deploymentMode === 'on_prem_l4' || monthlyMinutes >= 250_000 ? 48 : monthlyMinutes >= 75_000 ? 38 : 32;
  const wholesalePaise = marginPct === 48 ? 42 : marginPct === 38 ? 52 : 65;
  const estPartnerMonthlyMarginInr = Math.round(((monthlyMinutes * wholesalePaise) / 100) * (marginPct / (100 - marginPct)));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyName.trim() || !contactName.trim() || !workEmail.trim()) {
      toast('Please fill company name, contact name, and work email.');
      return;
    }
    setSubmitting(true);
    try {
      if (backendStatus === 'live') {
        const res = await api.applyPartner({
          company_name: companyName.trim(),
          contact_name: contactName.trim(),
          work_email: workEmail.trim(),
          monthly_minutes: monthlyMinutes,
          deployment_mode: deploymentMode,
          primary_vertical: primaryVertical,
          notes: notes.trim(),
        });
        const l = res.lead;
        setSubmittedQuote(`Submitted (${l.lead_id}) · ${l.partner_tier} · ${l.estimated_partner_margin_pct}% Partner Margin`);
        toast('Partner application recorded in SQLite WAL.');
      } else {
        setSubmittedQuote(`Preview Quote Prepared · ${marginPct}% Margin · ₹${(wholesalePaise / 100).toFixed(2)}/min wholesale`);
        toast('Prepared interactive partner commercial quote.');
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : 'Unable to submit partner application');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div data-testid="partners-page" className="mx-auto max-w-[1260px] px-4 py-8 sm:px-6">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="text-xs font-extrabold uppercase tracking-[0.12em]" style={{ color: 'var(--brand-saffron)' }}>
            White-Label · System Integrators · BPOs · Sovereign VPC
          </span>
          <h1 className="font-display mt-1 text-3xl sm:text-5xl" style={{ color: 'var(--ink-primary)' }}>
            White-Label Sovereign Voice Partner Program
          </h1>
          <p className="mt-2 max-w-2xl text-sm" style={{ color: 'var(--ink-secondary)' }}>
            Resell or embed Vaani-Pulse™, Vaani-Bridge™, Vaani-Voice™ HD, and Vaani-Vision™ Pro under your own brand with 32–48% partner margin and zero foreign AI API dependency.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-bold" style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
          <ShieldCheck className="h-4 w-4" /> DPDP Act 2023 &amp; TRAI DND Built-In
        </span>
      </div>

      {/* 3 Tiers */}
      <div className="mb-8 grid gap-5 md:grid-cols-3">
        {PARTNER_TIERS.map((t) => (
          <div key={t.id} className="vs-card flex flex-col justify-between p-6">
            <div>
              <div className="mb-2 flex items-center justify-between gap-2">
                <Award className="h-5 w-5" style={{ color: 'var(--brand-saffron)' }} />
                <span className="font-mono-tabular rounded-full px-2.5 py-0.5 text-xs font-bold" style={{ background: 'var(--brand-emerald-soft)', color: 'var(--brand-emerald)' }}>
                  {t.margin}
                </span>
              </div>
              <h2 className="text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                {t.name}
              </h2>
              <div className="font-mono-tabular mt-1 text-xs font-bold" style={{ color: 'var(--brand-saffron)' }}>
                {t.wholesale}
              </div>
              <ul className="mt-4 space-y-2 text-xs" style={{ color: 'var(--ink-secondary)' }}>
                {t.perks.map((p) => (
                  <li key={p} className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
                    <span>{p}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        ))}
      </div>

      {/* Margin Estimator + Application Intake */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="vs-card p-6">
          <div className="mb-4 flex items-center gap-2 text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            <Handshake className="h-5 w-5" style={{ color: 'var(--brand-saffron)' }} />
            Partner Margin &amp; Commercial Estimator
          </div>

          <div className="mb-4 flex items-center justify-between text-xs font-bold">
            <span style={{ color: 'var(--ink-secondary)' }}>Monthly Vernacular Call Volume</span>
            <span className="font-mono-tabular text-sm" style={{ color: 'var(--brand-saffron)' }}>
              {monthlyMinutes.toLocaleString()} mins / mo
            </span>
          </div>
          <input
            aria-label="Partner monthly minutes slider"
            type="range"
            min={10000}
            max={500000}
            step={10000}
            value={monthlyMinutes}
            onChange={(e) => setMonthlyMinutes(Number(e.target.value))}
            className="mb-5 w-full"
            style={{ accentColor: 'var(--brand-saffron)' }}
          />

          <div className="mb-5 grid grid-cols-2 gap-2">
            {(
              [
                ['white_label_cloud', 'White-Label Sovereign Cloud'],
                ['on_prem_l4', 'On-Premises Dedicated VPC'],
              ] as const
            ).map(([mode, label]) => (
              <button
                key={mode}
                type="button"
                onClick={() => setDeploymentMode(mode)}
                className="rounded-xl border px-3 py-2.5 text-xs font-bold"
                style={{
                  background: deploymentMode === mode ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)',
                  borderColor: deploymentMode === mode ? 'var(--brand-emerald)' : 'var(--border-hairline)',
                  color: 'var(--ink-primary)',
                }}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-3 text-center sm:grid-cols-3">
            <div className="rounded-xl p-3" style={{ background: 'var(--bg-subtle)' }}>
              <div className="font-mono-tabular text-xl font-extrabold" style={{ color: 'var(--brand-emerald)' }}>
                {marginPct}%
              </div>
              <div className="text-[11px]" style={{ color: 'var(--ink-muted)' }}>Partner Margin</div>
            </div>
            <div className="rounded-xl p-3" style={{ background: 'var(--bg-subtle)' }}>
              <div className="font-mono-tabular text-xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
                ₹{(wholesalePaise / 100).toFixed(2)}
              </div>
              <div className="text-[11px]" style={{ color: 'var(--ink-muted)' }}>Wholesale / min</div>
            </div>
            <div className="rounded-xl p-3" style={{ background: 'var(--bg-subtle)' }}>
              <div className="font-mono-tabular text-xl font-extrabold" style={{ color: 'var(--brand-saffron)' }}>
                ₹{(estPartnerMonthlyMarginInr / 1000).toFixed(0)}K
              </div>
              <div className="text-[11px]" style={{ color: 'var(--ink-muted)' }}>Est. Profit / mo</div>
            </div>
          </div>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="vs-card p-6">
          <div className="mb-4 flex items-center gap-2 text-lg font-extrabold" style={{ color: 'var(--ink-primary)' }}>
            <Building2 className="h-5 w-5" style={{ color: 'var(--brand-blue)' }} />
            Apply for Sovereign Partner Onboarding
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <input aria-label="Company Name" placeholder="Company / SI Name" value={companyName} onChange={(e) => setCompanyName(e.target.value)} className="vs-input text-xs" required />
            <input aria-label="Contact Name" placeholder="Primary Contact Name" value={contactName} onChange={(e) => setContactName(e.target.value)} className="vs-input text-xs" required />
            <input aria-label="Work Email" type="email" placeholder="name@company.in" value={workEmail} onChange={(e) => setWorkEmail(e.target.value)} className="vs-input text-xs" required />
            <select aria-label="Primary Industry Vertical" value={primaryVertical} onChange={(e) => setPrimaryVertical(e.target.value)} className="vs-select text-xs">
              <option value="bfsi">BFSI &amp; Collections</option>
              <option value="recruitment">AI Recruitment</option>
              <option value="ecommerce">E-Commerce &amp; D2C</option>
              <option value="logistics">Logistics &amp; Dispatch</option>
              <option value="customer-support">Customer Support &amp; OPD</option>
              <option value="bpo">BPO &amp; Enterprise Desk</option>
            </select>
          </div>
          <textarea aria-label="Deployment Notes" placeholder="Target languages, SIP trunks (Exotel/Plivo/Twilio), or on-prem requirements..." rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} className="vs-textarea mt-3 text-xs" />
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <button type="submit" disabled={submitting} className="rounded-full px-6 py-2.5 text-xs font-bold text-white" style={{ background: 'var(--brand-saffron)' }}>
              {submitting ? 'Submitting...' : 'Apply Now →'}
            </button>
            {submittedQuote && (
              <span data-testid="partner-submit-confirmation" className="font-mono-tabular text-xs font-bold" style={{ color: 'var(--brand-emerald)' }}>
                {submittedQuote}
              </span>
            )}
          </div>
        </form>
      </div>
    </div>
  );
};
