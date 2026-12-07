import React from 'react';
import { Camera, CameraOff, Languages, ScanLine, ShieldCheck, Upload } from 'lucide-react';

interface QVisionToolbarProps {
  cameraActive: boolean;
  onToggleCamera: () => void;
  onFileSelected: (file: File) => void;
  translateEnabled: boolean;
  onToggleTranslate: () => void;
  langName: string;
  redactPii: boolean;
  onTogglePii: () => void;
  scanning: boolean;
  onRunScan: () => void;
}

export const QVisionToolbar: React.FC<QVisionToolbarProps> = ({
  cameraActive,
  onToggleCamera,
  onFileSelected,
  translateEnabled,
  onToggleTranslate,
  langName,
  redactPii,
  onTogglePii,
  scanning,
  onRunScan,
}) => (
  <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
    <div>
      <h3 className="text-xl font-extrabold" style={{ color: 'var(--ink-primary)' }}>
        Q-Vision AI™ — Camera, Photo &amp; Document Scanner
      </h3>
      <p className="mt-1 text-xs" style={{ color: 'var(--ink-muted)' }}>
        1. Upload ID/photo or enable camera → 2. Toggle Translation / Mask PII → 3. View Clean Text, KV, JSON &amp; Grounding.
      </p>
    </div>
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        onClick={onToggleCamera}
        className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold"
        style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
      >
        {cameraActive ? <CameraOff className="h-3.5 w-3.5 text-rose-500" /> : <Camera className="h-3.5 w-3.5" />}
        {cameraActive ? 'Pause Camera' : 'Enable Camera'}
      </button>
      <label
        className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold"
        style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-strong)', color: 'var(--ink-primary)' }}
      >
        <Upload className="h-3.5 w-3.5" /> Upload Photo / ID
        <input
          type="file"
          accept="image/*"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.currentTarget.value = '';
            if (file) onFileSelected(file);
          }}
        />
      </label>
      <button
        type="button"
        data-testid="qvision-translate-toggle"
        aria-pressed={translateEnabled}
        onClick={onToggleTranslate}
        className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold"
        style={{
          backgroundColor: translateEnabled ? 'var(--brand-saffron-soft)' : 'var(--bg-subtle)',
          borderColor: translateEnabled ? 'var(--brand-saffron)' : 'var(--border-hairline)',
          color: translateEnabled ? 'var(--brand-saffron)' : 'var(--ink-muted)',
        }}
      >
        <Languages className="h-3.5 w-3.5" />
        {translateEnabled ? `Translate: ON (${langName})` : 'Translate: OFF (Original)'}
      </button>
      <button
        type="button"
        data-testid="qvision-pii-toggle"
        aria-pressed={redactPii}
        onClick={onTogglePii}
        className="inline-flex items-center gap-1 rounded-full border px-3 py-1.5 text-xs font-bold"
        style={{
          backgroundColor: redactPii ? 'var(--brand-emerald-soft)' : 'var(--bg-subtle)',
          borderColor: redactPii ? 'var(--brand-emerald)' : 'var(--border-hairline)',
          color: redactPii ? 'var(--brand-emerald)' : 'var(--ink-muted)',
        }}
      >
        <ShieldCheck className="h-3.5 w-3.5" /> Mask PII: {redactPii ? 'ON' : 'OFF'}
      </button>
      <button
        type="button"
        data-testid="qvision-scan-btn"
        onClick={onRunScan}
        disabled={scanning}
        className="inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-bold text-white"
        style={{ backgroundColor: 'var(--brand-saffron)' }}
      >
        <ScanLine className="h-3.5 w-3.5" /> {scanning ? 'Scanning...' : translateEnabled ? 'Scan & Translate' : 'Scan & Extract'}
      </button>
    </div>
  </div>
);
