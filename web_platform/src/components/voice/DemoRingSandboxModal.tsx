import React, { useEffect, useState } from 'react';
import { CheckCircle2, Lock, PhoneCall, ShieldAlert, ShieldCheck, X } from 'lucide-react';
import { usePlatform } from '../../context/usePlatform';

interface DemoRingSandboxModalProps {
  open: boolean;
  onClose: () => void;
  agentId: string;
  initialPhone?: string;
}

interface SandboxStatusFlags {
  pin_configured: boolean;
  allowlist_configured: boolean;
  allowlist_count: number;
  plivo_configured: boolean;
  exotel_configured: boolean;
  carrier_recording_ready: boolean;
  plivo_from_masked: string;
  ready: boolean;
}

export const DemoRingSandboxModal: React.FC<DemoRingSandboxModalProps> = ({
  open,
  onClose,
  agentId,
  initialPhone,
}) => {
  const { backendStatus, api, toast } = usePlatform();
  const [phone, setPhone] = useState(initialPhone && initialPhone.trim().length > 0 ? initialPhone : '+91');
  const [pin, setPin] = useState('');
  const [provider, setProvider] = useState<'plivo' | 'exotel'>('plivo');
  const [submitting, setSubmitting] = useState(false);
  const [resultMsg, setResultMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');
  const [sandboxStatus, setSandboxStatus] = useState<SandboxStatusFlags | null>(null);

  useEffect(() => {
    if (!open || backendStatus !== 'live' || typeof api.getDemoRingStatus !== 'function') {
      return;
    }
    let cancelled = false;
    void api
      .getDemoRingStatus()
      .then((res) => {
        if (!cancelled) {
          setSandboxStatus(res);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSandboxStatus(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [api, backendStatus, open]);

  const visibleSandboxStatus = backendStatus === 'live' ? sandboxStatus : null;

  if (!open) return null;

  const handleSubmit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setErrorMsg('');
    setResultMsg('');
    if (pin.trim().length < 8) {
      setErrorMsg('Demo PIN must be at least 8 characters.');
      return;
    }
    if (backendStatus !== 'live') {
      setErrorMsg('Live GPU & telephony gateway must be connected before placing a sandbox ring.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.triggerDemoRing({
        phone: phone.trim(),
        pin: pin.trim(),
        provider,
        agent_id: agentId,
      });
      const okMsg = `Ringing ${res.recipient_masked} via ${res.provider.toUpperCase()} (${res.call_id})`;
      setResultMsg(okMsg);
      toast(okMsg);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Sandbox ring request rejected';
      setErrorMsg(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="demo-ring-modal-title"
      data-testid="demo-ring-sandbox-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
    >
      <div
        className="w-full max-w-md rounded-2xl border p-6 shadow-2xl"
        style={{
          background: 'var(--bg-surface-solid)',
          borderColor: 'var(--border-strong)',
          color: 'var(--ink-primary)',
        }}
      >
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider" style={{ color: 'var(--brand-saffron)' }}>
              <Lock className="h-3.5 w-3.5" /> PIN-Protected Carrier Sandbox
            </div>
            <h3 id="demo-ring-modal-title" className="mt-1 text-lg font-extrabold">
              Carrier Sandbox Test (PIN)
            </h3>
          </div>
          <button
            type="button"
            aria-label="Close sandbox test modal"
            onClick={onClose}
            className="rounded-lg p-1.5"
            style={{ color: 'var(--ink-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <p className="mb-3 text-xs leading-relaxed" style={{ color: 'var(--ink-muted)' }}>
          Private founder sandbox only. Server strictly rejects any number not pre-verified in
          VAANISETU_DEMO_ALLOWED_NUMBERS and caps outbound rings at 3 per hour.
        </p>

        {visibleSandboxStatus && (
          <div
            data-testid="demo-ring-status-banner"
            className="mb-3 rounded-xl border p-2.5 text-[11px]"
            style={{
              background: visibleSandboxStatus.ready ? 'var(--brand-emerald-soft)' : 'var(--brand-saffron-soft)',
              borderColor: visibleSandboxStatus.ready ? 'rgba(16,185,129,0.35)' : 'var(--brand-saffron)',
              color: 'var(--ink-primary)',
            }}
          >
            <div className="mb-1 flex items-center gap-1.5 font-extrabold">
              {visibleSandboxStatus.ready ? (
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-emerald)' }} />
              ) : (
                <ShieldAlert className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-saffron)' }} />
              )}
              <span>
                {visibleSandboxStatus.ready
                  ? `Carrier Sandbox Armed (${visibleSandboxStatus.plivo_configured ? `Plivo ${visibleSandboxStatus.plivo_from_masked}` : 'Exotel'})`
                  : 'Server Sandbox Setup Incomplete'}
              </span>
            </div>
            <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[10px]" style={{ color: 'var(--ink-secondary)' }}>
              <span>Plivo: {visibleSandboxStatus.plivo_configured ? `OK (${visibleSandboxStatus.plivo_from_masked})` : 'Not set'}</span>
              <span>PIN Env: {visibleSandboxStatus.pin_configured ? 'Armed' : 'Missing VAANISETU_DEMO_CALL_PIN'}</span>
              <span>Allowlist: {visibleSandboxStatus.allowlist_configured ? `${visibleSandboxStatus.allowlist_count} whitelisted` : 'Missing VAANISETU_DEMO_ALLOWED_NUMBERS'}</span>
            </div>
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3">
          <div>
            <label htmlFor="sandbox-carrier" className="mb-1 block text-xs font-bold" style={{ color: 'var(--ink-secondary)' }}>
              Verified Trial Sandbox Carrier
            </label>
            <select
              id="sandbox-carrier"
              value={provider}
              onChange={(e) => setProvider(e.target.value === 'exotel' ? 'exotel' : 'plivo')}
              className="vs-select text-xs"
            >
              <option value="plivo">Plivo Trial Sandbox (8 kHz Stream)</option>
              <option value="exotel">Exotel India Trial Sandbox</option>
            </select>
          </div>

          <div>
            <label htmlFor="sandbox-phone" className="mb-1 block text-xs font-bold" style={{ color: 'var(--ink-secondary)' }}>
              Whitelisted +91 Sandbox Number
            </label>
            <input
              id="sandbox-phone"
              type="tel"
              required
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91XXXXXXXXXX"
              className="vs-input font-mono-tabular text-xs"
            />
          </div>

          <div>
            <label htmlFor="sandbox-pin" className="mb-1 block text-xs font-bold" style={{ color: 'var(--ink-secondary)' }}>
              Demo PIN (X-Demo-Pin)
            </label>
            <input
              id="sandbox-pin"
              type="password"
              required
              autoComplete="off"
              value={pin}
              onChange={(e) => setPin(e.target.value)}
              placeholder="Min 8 characters"
              className="vs-input font-mono-tabular text-xs"
            />
          </div>

          {errorMsg && (
            <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs font-semibold text-red-500">
              {errorMsg}
            </div>
          )}

          {resultMsg && (
            <div
              className="flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold"
              style={{
                background: 'var(--brand-emerald-soft)',
                borderColor: 'var(--brand-emerald)',
                color: 'var(--brand-emerald)',
              }}
            >
              <ShieldCheck className="h-4 w-4 shrink-0" />
              <span>{resultMsg}</span>
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border px-4 py-2 text-xs font-bold"
              style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-secondary)' }}
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold text-white disabled:opacity-60"
              style={{ background: 'var(--brand-saffron)' }}
            >
              <PhoneCall className="h-3.5 w-3.5" />
              {submitting ? 'Verifying...' : 'Ring Whitelisted Phone'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
