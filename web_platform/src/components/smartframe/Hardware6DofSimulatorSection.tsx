import React, { useState } from 'react';
import { ChevronDown, ChevronUp, Glasses } from 'lucide-react';
import { Pose6Dof, SmartGlassesWebGLRig } from './SmartGlassesWebGLRig';

interface Hardware6DofSimulatorSectionProps {
  enable3D: boolean;
  theme: 'light' | 'dark';
  scanning: boolean;
  pose: Pose6Dof;
  onPoseChange: (pose: Pose6Dof) => void;
  glbUrl?: string;
}

export const Hardware6DofSimulatorSection: React.FC<Hardware6DofSimulatorSectionProps> = ({
  enable3D,
  theme,
  scanning,
  pose,
  onPoseChange,
  glbUrl,
}) => {
  const [open, setOpen] = useState(false);
  const summary = 'Yaw ' + pose.yaw + ' deg · Pitch ' + pose.pitch + ' deg · Roll ' + pose.roll + ' deg';

  return (
    <div
      className="mt-4 rounded-2xl border border-[var(--border-hairline)] p-3"
      style={{ backgroundColor: 'var(--bg-subtle)' }}
    >
      <button
        type="button"
        data-testid="toggle-hardware-6dof-btn"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full flex-wrap items-center justify-between gap-2 text-left"
      >
        <span className="inline-flex items-center gap-2 text-xs font-extrabold" style={{ color: 'var(--ink-primary)' }}>
          <Glasses className="h-4 w-4 text-[#F26419]" />
          3D Hardware 6-DoF Simulator
        </span>
        <span className="inline-flex items-center gap-2 text-[11px] font-bold" style={{ color: 'var(--ink-secondary)' }}>
          <span className="font-mono-tabular hidden sm:inline">{summary}</span>
          {open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </span>
      </button>

      {open && (
        <div className="mt-3">
          <SmartGlassesWebGLRig
            enable3D={enable3D}
            theme={theme}
            scanning={scanning}
            pose={pose}
            onPoseChange={onPoseChange}
            glbUrl={glbUrl}
          />
        </div>
      )}
    </div>
  );
};
