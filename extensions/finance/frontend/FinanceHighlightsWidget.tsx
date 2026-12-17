import { useState } from "react";
import type { CustomWidgetProps } from "@sdk";

interface HighlightItem {
  label: string;
  value: string;
  numeric?: number | null;
  detail?: string;
}

interface HighlightSection {
  name: string;
  kpis: HighlightItem[];
  items: HighlightItem[];
}

interface FinanceHighlightsData {
  style?: "summary_breakdown" | "progress" | "stat_grid" | "list";
  sections?: HighlightSection[];
  spreadsheet_url?: string;
}

export function FinanceHighlightsWidget({ data }: CustomWidgetProps<Record<string, unknown>>) {
  const payload = data as FinanceHighlightsData;
  const sections = Array.isArray(payload.sections) ? payload.sections : [];
  const [selectedIdx, setSelectedIdx] = useState(0);

  if (sections.length === 0) {
    return (
      <div className="flex-1 h-full flex items-center justify-center text-center px-2">
        <p className="text-[12px] text-ink-muted leading-snug">
          No extra sections mapped yet. Re-map with Nebi to surface sections like shared bills or
          goals.
        </p>
      </div>
    );
  }

  const active = sections[Math.min(selectedIdx, sections.length - 1)];
  if (!active) {
    return null;
  }
  const style = payload.style ?? "summary_breakdown";
  const allItems = [...active.kpis, ...active.items];
  const maxItemNum = Math.max(
    1,
    ...active.items.map((it) => (typeof it.numeric === "number" ? Math.abs(it.numeric) : 0)),
  );

  return (
    <div className="flex flex-col gap-2 h-full min-h-0">
      <div className="flex items-center justify-between gap-2 shrink-0">
        {sections.length === 1 ? (
          <span className="text-[11px] font-semibold text-ink-secondary truncate">
            {active.name}
          </span>
        ) : (
          <div className="flex items-center gap-1 overflow-x-auto min-w-0">
            {sections.map((sec, idx) => (
              <button
                key={sec.name}
                type="button"
                onClick={() => setSelectedIdx(idx)}
                className={`text-[10px] px-2 py-0.5 rounded-[3px] border truncate cursor-pointer transition-colors ${
                  idx === selectedIdx
                    ? "border-accent/50 bg-accent/15 text-accent font-medium"
                    : "border-border-subtle bg-inset text-ink-muted hover:text-ink-primary"
                }`}
              >
                {sec.name}
              </button>
            ))}
          </div>
        )}
      </div>

      {style === "progress" && active.kpis.length >= 2 ? (
        (() => {
          const [kpiA, kpiB] = active.kpis;
          if (!kpiA || !kpiB) {
            return null;
          }
          const current = typeof kpiA.numeric === "number" ? Math.abs(kpiA.numeric) : 0;
          const target = typeof kpiB.numeric === "number" ? Math.abs(kpiB.numeric) : 1;
          const pct = Math.min(100, Math.max(0, Math.round((current / Math.max(target, 1)) * 100)));
          return (
            <div className="flex flex-col gap-2 flex-1 min-h-0">
              <div className="rounded-[5px] border border-accent/30 bg-accent/10 px-2.5 py-2 space-y-1.5">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-[11px] text-ink-secondary truncate">{kpiA.label}</span>
                  <span className="text-[13px] font-semibold tabular-nums text-accent">
                    {pct}%
                  </span>
                </div>
                <div className="h-1.5 w-full rounded-full bg-inset overflow-hidden">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${pct}%` }} />
                </div>
                <div className="flex items-center justify-between text-[10px] text-ink-muted tabular-nums">
                  <span>{kpiA.value}</span>
                  <span>
                    {kpiB.label}: {kpiB.value}
                  </span>
                </div>
              </div>
              {active.items.length > 0 && (
                <div className="flex-1 min-h-0 overflow-y-auto space-y-1 pr-0.5">
                  {active.items.map((it) => (
                    <div
                      key={it.label}
                      className="flex items-center justify-between gap-2 text-[11px]"
                    >
                      <span className="text-ink-secondary truncate">{it.label}</span>
                      <span className="font-medium tabular-nums text-ink-primary shrink-0">
                        {it.value}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })()
      ) : style === "stat_grid" ? (
        <div className="grid grid-cols-2 gap-1.5 flex-1 min-h-0 overflow-y-auto content-start">
          {allItems.slice(0, 6).map((it, idx) => (
            <div
              key={it.label}
              className={`rounded-[5px] border px-2 py-1.5 min-w-0 ${
                idx === 0
                  ? "border-accent/35 bg-accent/10"
                  : "border-border-subtle bg-inset"
              }`}
            >
              <div className="text-[10px] text-ink-muted truncate">{it.label}</div>
              <div className="text-[12px] font-semibold tabular-nums text-ink-primary truncate mt-0.5">
                {it.value}
              </div>
            </div>
          ))}
        </div>
      ) : style === "list" ? (
        <div className="flex-1 min-h-0 overflow-y-auto divide-y divide-border-subtle/50 pr-0.5">
          {allItems.map((it) => (
            <div
              key={it.label}
              className="py-1.5 first:pt-0 flex items-center justify-between gap-2 text-[12px]"
            >
              <span className="text-ink-primary truncate">{it.label}</span>
              <span className="font-medium tabular-nums text-ink-secondary shrink-0">
                {it.value}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <div className="flex flex-col gap-2 flex-1 min-h-0">
          {active.kpis.length > 0 && (
            <div
              className={`grid gap-1.5 shrink-0 ${
                active.kpis.length > 1 ? "grid-cols-2" : "grid-cols-1"
              }`}
            >
              {active.kpis.slice(0, 2).map((kpi, idx) => (
                <div
                  key={kpi.label}
                  className={`rounded-[5px] border px-2 py-1 min-w-0 ${
                    idx === 0
                      ? "border-accent/35 bg-accent/10"
                      : "border-border-subtle bg-inset"
                  }`}
                >
                  <div
                    className={`text-[10px] truncate ${
                      idx === 0 ? "text-accent font-medium" : "text-ink-muted"
                    }`}
                  >
                    {kpi.label}
                  </div>
                  <div
                    className={`text-[13px] font-semibold tabular-nums truncate ${
                      idx === 0 ? "text-ink-primary" : "text-ink-secondary"
                    }`}
                  >
                    {kpi.value}
                  </div>
                </div>
              ))}
            </div>
          )}

          {active.items.length > 0 && (
            <div className="flex-1 min-h-0 overflow-y-auto space-y-1.5 pr-0.5">
              {active.items.map((it) => {
                const num = typeof it.numeric === "number" ? Math.abs(it.numeric) : 0;
                const widthPct = num > 0 ? Math.max(6, Math.round((num / maxItemNum) * 100)) : 0;
                return (
                  <div key={it.label} className="space-y-0.5">
                    <div className="flex items-center justify-between gap-2 text-[11px]">
                      <span className="text-ink-primary truncate">{it.label}</span>
                      <span className="tabular-nums text-ink-secondary shrink-0">{it.value}</span>
                    </div>
                    {widthPct > 0 && (
                      <div className="h-1 w-full rounded-full bg-inset overflow-hidden">
                        <div
                          className="h-full rounded-full bg-accent/65"
                          style={{ width: `${widthPct}%` }}
                        />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

