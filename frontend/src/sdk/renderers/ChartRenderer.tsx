import { useState } from "react";
import type { ChartWidgetPayload, SeriesTone } from "../types";

const SERIES_COLORS: Record<SeriesTone, string> = {
  primary: "var(--color-accent-primary)",
  positive: "var(--color-status-positive)",
  warm: "var(--color-status-warm)",
  lavender: "var(--color-chart-series-4)",
};

function formatChartValue(value: number, prefix?: string | null): string {
  const formatted = value.toLocaleString("en-US", {
    minimumFractionDigits: Number.isInteger(value) ? 0 : 2,
    maximumFractionDigits: 2,
  });
  return prefix ? `${prefix} ${formatted}` : formatted;
}

export function ChartRenderer({ data }: { data: ChartWidgetPayload }) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const labels = data.labels ?? [];
  const series = data.series ?? [];
  const allValues = series.flatMap((s) => s.values);
  const maxVal = Math.max(1, ...allValues, 0);
  const chartType = data.chart_type ?? "bar";
  const count = labels.length;

  const activeIdx =
    hoveredIdx !== null && hoveredIdx >= 0 && hoveredIdx < count ? hoveredIdx : null;
  const activePct =
    activeIdx !== null && count > 0
      ? Math.min(82, Math.max(18, ((activeIdx + 0.5) / count) * 100))
      : 50;

  return (
    <div className="flex-1 flex flex-col gap-2 min-h-0">
      {data.summary && (
        <p className="text-[12px] text-ink-secondary truncate tabular-nums">{data.summary}</p>
      )}

      <div
        className="relative flex-1 min-h-[72px] rounded-[4px] bg-inset border border-border-subtle p-2 flex flex-col"
        onMouseLeave={() => setHoveredIdx(null)}
      >
        {activeIdx !== null && (
          <div
            role="tooltip"
            style={{
              left: `${activePct}%`,
              transform: "translateX(-50%)",
              boxShadow: "var(--elevation-overlay)",
            }}
            className="pointer-events-none absolute top-1.5 z-10 rounded-[4px] border border-border-strong bg-surface px-2 py-1 whitespace-nowrap"
          >
            <div className="text-[10px] font-semibold text-ink-primary mb-0.5">
              {labels[activeIdx]}
            </div>
            <div className="flex flex-col gap-0.5">
              {series.map((s) => (
                <div
                  key={s.name}
                  className="flex items-center justify-between gap-2.5 text-[10px] tabular-nums"
                >
                  <span className="inline-flex items-center gap-1 text-ink-secondary">
                    <span
                      className="w-1.5 h-1.5 rounded-[2px] shrink-0"
                      style={{ backgroundColor: SERIES_COLORS[s.tone ?? "primary"] }}
                    />
                    {s.name}
                  </span>
                  <span className="font-semibold text-ink-primary">
                    {formatChartValue(s.values[activeIdx] ?? 0, data.value_prefix)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        <svg
          viewBox="0 0 240 96"
          className="w-full flex-1 min-h-0 overflow-visible"
          preserveAspectRatio="none"
          role="img"
          aria-label={data.summary ?? "Chart"}
        >
          {[24, 48, 72].map((y) => (
            <line
              key={y}
              x1="0"
              x2="240"
              y1={y}
              y2={y}
              stroke="var(--color-border-subtle)"
              strokeWidth="1"
            />
          ))}

          {activeIdx !== null && count > 0 && (
            <rect
              x={(activeIdx * 240) / count}
              y="0"
              width={240 / count}
              height="94"
              rx="2"
              fill="var(--color-bg-hover)"
              opacity="0.45"
            />
          )}

          {chartType === "bar" &&
            count > 0 &&
            labels.map((_, idx) => {
              const groupWidth = 240 / count;
              const barGap = 2;
              const innerWidth = Math.max(4, groupWidth - 8);
              const barWidth = Math.max(
                3,
                (innerWidth - barGap * Math.max(0, series.length - 1)) / Math.max(1, series.length),
              );
              return series.map((s, sIdx) => {
                const val = s.values[idx] ?? 0;
                const height = Math.max(2, (val / maxVal) * 84);
                const x = idx * groupWidth + 4 + sIdx * (barWidth + barGap);
                const y = 92 - height;
                return (
                  <rect
                    key={`${s.name}-${idx}`}
                    x={x}
                    y={y}
                    width={barWidth}
                    height={height}
                    rx="1.5"
                    fill={SERIES_COLORS[s.tone ?? "primary"]}
                    opacity={activeIdx === null || activeIdx === idx ? 1 : 0.5}
                  />
                );
              });
            })}

          {chartType === "line" &&
            count > 1 &&
            series.map((s) => {
              const pts = s.values
                .slice(0, count)
                .map((val, idx) => {
                  const x = (idx / (count - 1)) * 232 + 4;
                  const y = 90 - (val / maxVal) * 82;
                  return `${x.toFixed(1)},${y.toFixed(1)}`;
                })
                .join(" ");
              return (
                <polyline
                  key={s.name}
                  fill="none"
                  stroke={SERIES_COLORS[s.tone ?? "primary"]}
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  points={pts}
                />
              );
            })}

          {count > 0 &&
            labels.map((label, idx) => (
              <rect
                key={`hit-${label}-${idx}`}
                x={(idx * 240) / count}
                y="0"
                width={240 / count}
                height="96"
                fill="transparent"
                className="cursor-pointer"
                onMouseEnter={() => setHoveredIdx(idx)}
              />
            ))}
        </svg>

        {labels.length > 0 && (
          <div className="flex items-center justify-between gap-1 pt-1 text-[11px] text-ink-muted tabular-nums">
            {labels.map((label, idx) => (
              <span
                key={`${label}-${idx}`}
                className={`truncate transition-colors ${
                  activeIdx === idx ? "text-ink-primary font-medium" : ""
                }`}
              >
                {label}
              </span>
            ))}
          </div>
        )}
      </div>

      {series.length > 1 && (
        <div className="flex flex-wrap items-center gap-3 text-[11px] text-ink-secondary">
          {series.map((s) => (
            <span key={s.name} className="inline-flex items-center gap-1.5">
              <span
                className="w-2 h-2 rounded-[2px]"
                style={{ backgroundColor: SERIES_COLORS[s.tone ?? "primary"] }}
              />
              {s.name}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
