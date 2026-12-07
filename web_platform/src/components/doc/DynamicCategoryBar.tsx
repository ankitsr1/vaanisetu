import React from 'react';
import { Sparkles } from 'lucide-react';

export interface DocumentCategoryItem {
  slug: string;
  label: string;
  is_builtin: boolean;
  usage_count: number;
  is_newly_created?: boolean;
}

interface DynamicCategoryBarProps {
  categories: DocumentCategoryItem[];
  selectedLabel: string;
  autoCreatedLabel?: string | null;
  onSelect: (label: string) => void;
}

export const DynamicCategoryBar: React.FC<DynamicCategoryBarProps> = ({
  categories,
  selectedLabel,
  autoCreatedLabel,
  onSelect,
}) => (
  <div data-testid="doc-dynamic-category-bar" className="mb-6 space-y-2">
    <div className="flex flex-wrap gap-2">
      {categories.map((cat) => {
        const active = cat.label.toLowerCase() === selectedLabel.toLowerCase();
        const isFresh =
          Boolean(cat.is_newly_created) ||
          Boolean(
            autoCreatedLabel &&
              cat.label.toLowerCase() === autoCreatedLabel.toLowerCase(),
          );
        return (
          <button
            key={cat.slug}
            type="button"
            aria-pressed={active}
            onClick={() => onSelect(cat.label)}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-[transform,border-color,box-shadow,opacity]"
            style={{
              backgroundColor: active ? 'var(--brand-saffron-soft)' : 'var(--bg-surface)',
              borderColor: active ? 'var(--brand-saffron)' : 'var(--border-hairline)',
              color: active ? 'var(--brand-saffron)' : 'var(--ink-secondary)',
            }}
          >
            <span>{cat.label}</span>
            {!cat.is_builtin && (
              <span
                className="inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 font-mono text-[10px] font-bold"
                style={{
                  backgroundColor: 'var(--brand-emerald-soft)',
                  color: 'var(--brand-emerald)',
                }}
              >
                <Sparkles className="h-2.5 w-2.5" />
                {isFresh ? 'New · Saved' : 'Saved'}
              </span>
            )}
          </button>
        );
      })}
    </div>
  </div>
);
