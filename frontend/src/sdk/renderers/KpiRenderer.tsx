import type { DeltaTone, KpiWidgetPayload } from "../types";

const DELTA_STYLES: Record<DeltaTone, { color: string; bg: string }> = {
  neutral: {
    color: "var(--color-text-secondary)",
    bg: "var(--color-bg-inset)",
  },
  positive: {
    color: "var(--color-status-positive)",
    bg: "var(--color-status-positive-muted)",
  },
  negative: {
    color: "var(--color-status-danger)",
    bg: "var(--color-status-danger-muted)",
  },
  warm: {
    color: "var(--color-status-warm)",
    bg: "var(--color-status-warm-muted)",
  },
};

export function KpiRenderer({ data }: { data: KpiWidgetPayload }) {
  const deltaTone = data.delta_tone ?? "neutral";
  const deltaStyle = DELTA_STYLES[deltaTone];
  const spark = data.sparkline ?? [];

  let sparkPoints = "";
  if (spark.length >= 2) {
    const minVal = Math.min(...spark);
    const maxVal = Math.max(...spark);
    const span = maxVal - minVal || 1;
    sparkPoints = spark
      .map((val, idx) => {
        const x = (idx / (spark.length - 1)) * 100;
        const y = 24 - ((val - minVal) / span) * 20;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  }

  return (
    <div className="flex-1 flex flex-col justify-between gap-2 min-h-0">
      <div className="flex items-baseline justify-between gap-2">
        <div className="flex items-baseline gap-1.5 min-w-0">
          <span className="text-[22px] leading-[1.15] font-semibold tracking-[-0.02em] text-ink-primary tabular-nums truncate">
            {data.value}
          </span>
          {data.unit && (
            <span className="text-[12px] text-ink-secondary tabular-nums">{data.unit}</span>
          )}
        </div>
        {data.delta && (
          <span
            className="px-1.5 py-0.5 rounded-[2px] text-[11px] font-medium tracking-[0.02em] tabular-nums shrink-0"
            style={{ color: deltaStyle.color, backgroundColor: deltaStyle.bg }}
          >
            {data.delta}
          </span>
        )}
      </div>

      {sparkPoints && (
        <svg viewBox="0 0 100 28" className="w-full h-7 overflow-visible" aria-hidden="true">
          <polyline
            fill="none"
            stroke="var(--color-accent-primary)"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
            points={sparkPoints}
          />
        </svg>
      )}

      <p className="text-[12px] text-ink-secondary truncate">{data.label}</p>
    </div>
  );
}
