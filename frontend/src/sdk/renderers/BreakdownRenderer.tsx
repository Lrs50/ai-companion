import type { BreakdownWidgetPayload, SeriesTone } from "../types";

const BAR_COLORS: Record<SeriesTone, string> = {
  primary: "var(--color-accent-primary)",
  positive: "var(--color-status-positive)",
  warm: "var(--color-status-warm)",
  lavender: "var(--color-chart-series-4)",
};

export function BreakdownRenderer({ data }: { data: BreakdownWidgetPayload }) {
  const items = data.items ?? [];
  const inferredMax = Math.max(1, ...items.map((item) => item.max_value ?? item.value));

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-2.5 pr-0.5">
      {items.map((item, idx) => {
        const denom = item.max_value && item.max_value > 0 ? item.max_value : inferredMax;
        const pct = Math.max(0, Math.min(100, (item.value / denom) * 100));
        return (
          <div key={`${item.label}-${idx}`} className="space-y-1">
            <div className="flex items-center justify-between gap-2 text-[12px]">
              <span className="text-ink-primary truncate">{item.label}</span>
              <span className="text-ink-secondary tabular-nums shrink-0">
                {item.display_value ?? String(item.value)}
              </span>
            </div>
            <div className="h-2 rounded-[2px] bg-inset overflow-hidden border border-border-subtle">
              <div
                className="h-full rounded-[2px] transition-all duration-[180ms]"
                style={{
                  width: `${pct}%`,
                  backgroundColor: BAR_COLORS[item.tone ?? "primary"],
                }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
