import { type FormEvent, useState } from "react";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Clock,
  ExternalLink,
  Eye,
  EyeOff,
  Send,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import type { CustomWidgetProps, ExtensionFrontendModule } from "@sdk";

interface FinanceOverviewData {
  status?: "ok" | "needs_review" | "unmapped" | "unconfigured";
  status_message?: string;
  spreadsheet_url?: string;
  spreadsheet_title?: string;
  sheet_name?: string;
  has_data?: boolean;
  has_income?: boolean;
  period?: string;
  currency_symbol?: string;
  net?: number;
  income?: number;
  expense?: number;
  future?: number;
  invested?: number;
  net_formatted?: string;
  income_formatted?: string;
  expense_formatted?: string;
  future_formatted?: string;
  invested_formatted?: string;
  spend_ratio?: number | null;
  savings_rate?: number | null;
  transaction_count?: number;
}

function buildMapPrompt(savedUrl: string, remap: boolean): string {
  const target = savedUrl ? ` (${savedUrl})` : "";
  const verb = remap ? "re-inspect" : "inspect";
  return `Use ONLY ext_finance_inspect_sheet and ext_finance_save_sheet_map to ${verb} my finance sheet${target}. Inspect all sections and formula links, then save the blueprint using section title labels when available (income_source, expense_source for paid cash/debit spend, future_source for credit/next-bill spend, investment_source, balance_source with exact balance_income_label / balance_investment_label / balance_free_label, extra_sources for any other useful sections like shared bills or goals, highlight_style ('summary_breakdown' | 'progress' | 'stat_grid' | 'list'), highlight_kpis for the headline row labels of extra_sources, and connections_note). Set note_column_header if a matrix has note columns, columns (role=Header pairs) if ANY section is a record table, and tab_mode='monthly_tabs' if there are monthly tabs.`;
}

function FinanceOverviewWidget({
  data,
  askCompanion,
}: CustomWidgetProps<Record<string, unknown>>) {
  const payload = data as FinanceOverviewData;
  const [hidden, setHidden] = useState(false);
  const [entryText, setEntryText] = useState("");

  const status = payload.status ?? "unconfigured";
  const savedUrl = payload.spreadsheet_url ?? "";
  const sheetTab = payload.sheet_name ?? "";
  const hasData = Boolean(payload.has_data);
  const hasIncome = payload.has_income !== false;

  function handleSendEntry(event: FormEvent) {
    event.preventDefault();
    const trimmed = entryText.trim();
    if (!trimmed) {
      return;
    }
    setEntryText("");
    askCompanion?.(
      `Log this finance entry to my connected sheet (ask a quick question if anything is unclear): ${trimmed}`,
    );
  }

  if (!hasData) {
    if (status === "unmapped" && savedUrl) {
      return (
        <div className="flex flex-col justify-between gap-2.5 h-full min-h-0">
          <div className="flex items-start justify-between gap-2">
            <p className="text-[12px] text-ink-secondary leading-snug">
              Sheet linked in settings. Let Nebi inspect its layout once to sync your overview.
            </p>
            <a
              href={savedUrl}
              target="_blank"
              rel="noreferrer"
              title="Open in Google Sheets"
              aria-label="Open in Google Sheets"
              className="w-6 h-6 rounded-[4px] flex items-center justify-center text-ink-muted hover:text-ink-primary hover:bg-hover shrink-0"
            >
              <ExternalLink className="w-3.5 h-3.5" />
            </a>
          </div>
          <button
            type="button"
            onClick={() => askCompanion?.(buildMapPrompt(savedUrl, false))}
            className="h-8 px-3 rounded-[4px] bg-accent text-ink-on-accent text-[12px] font-semibold hover:bg-accent-hover active:scale-[0.98] transition-all inline-flex items-center justify-center gap-1.5 cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>Inspect &amp; Map with Nebi</span>
          </button>
        </div>
      );
    }

    return (
      <div className="flex-1 h-full flex items-center justify-center text-center px-2">
        <p className="text-[12px] text-ink-muted leading-snug">
          Connect Google and add your sheet URL in Finance Sheet settings to see your overview.
        </p>
      </div>
    );
  }

  const symbol = payload.currency_symbol ?? "R$";
  const net = typeof payload.net === "number" ? payload.net : 0;
  const future = typeof payload.future === "number" ? payload.future : 0;
  const invested = typeof payload.invested === "number" ? payload.invested : 0;
  const netText = payload.net_formatted ?? `${symbol} 0.00`;
  const inText = payload.income_formatted ?? `${symbol} 0.00`;
  const outText = payload.expense_formatted ?? `${symbol} 0.00`;
  const futureText = payload.future_formatted ?? `${symbol} 0.00`;
  const investedText = payload.invested_formatted ?? `${symbol} 0.00`;
  const spendRatio =
    typeof payload.spend_ratio === "number" ? Math.max(0, payload.spend_ratio) : null;
  const savingsRate = typeof payload.savings_rate === "number" ? payload.savings_rate : null;

  const barPct = spendRatio !== null ? Math.min(100, spendRatio) : 0;
  const barTone =
    spendRatio === null
      ? "bg-border-strong"
      : spendRatio >= 100
        ? "bg-danger"
        : spendRatio >= 80
          ? "bg-warm"
          : "bg-positive";

  return (
    <div className="flex flex-col justify-between gap-1.5 h-full min-h-0">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="text-[11px] text-ink-muted">
              {hasIncome ? "Free balance" : "Total spent"}
            </span>
            {sheetTab && (
              <span className="text-[10px] px-1.5 py-0.25 rounded-[3px] bg-inset border border-border-subtle text-ink-secondary">
                {sheetTab}
              </span>
            )}
          </div>
          <div
            className={`text-[21px] leading-tight font-semibold tracking-[-0.02em] tabular-nums truncate ${
              hasIncome && net < 0 ? "text-danger" : "text-ink-primary"
            }`}
          >
            {hidden ? `${symbol} •••••` : hasIncome ? netText : outText}
          </div>
        </div>

        <div className="flex items-center gap-0.5 shrink-0">
          <button
            type="button"
            onClick={() => setHidden((prev) => !prev)}
            aria-label={hidden ? "Show balance amounts" : "Hide balance amounts"}
            title={hidden ? "Show amounts" : "Hide amounts"}
            className="w-6 h-6 rounded-[4px] flex items-center justify-center text-ink-muted hover:text-ink-primary hover:bg-hover cursor-pointer"
          >
            {hidden ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => askCompanion?.(buildMapPrompt(savedUrl, true))}
            title="Re-map sheet with Nebi"
            aria-label="Re-map sheet with Nebi"
            className="w-6 h-6 rounded-[4px] flex items-center justify-center text-ink-muted hover:text-ink-primary hover:bg-hover cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5" />
          </button>
          {savedUrl && (
            <a
              href={savedUrl}
              target="_blank"
              rel="noreferrer"
              title="Open in Google Sheets"
              aria-label="Open in Google Sheets"
              className="w-6 h-6 rounded-[4px] flex items-center justify-center text-ink-muted hover:text-ink-primary hover:bg-hover"
            >
              <ExternalLink className="w-3.5 h-3.5" />
            </a>
          )}
        </div>
      </div>

      {status === "needs_review" && (
        <div className="rounded-[4px] border border-warm/40 bg-warm/10 px-2 py-1 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <AlertTriangle className="w-3 h-3 text-warm shrink-0" />
            <span className="text-[11px] text-ink-primary truncate">Sheet layout changed.</span>
          </div>
          <button
            type="button"
            onClick={() => askCompanion?.(buildMapPrompt(savedUrl, true))}
            className="text-[11px] font-semibold text-accent hover:underline shrink-0 cursor-pointer"
          >
            Re-map
          </button>
        </div>
      )}

      {hasIncome && (
        <div className="grid grid-cols-2 gap-1.5">
          <div className="rounded-[5px] border border-positive/25 bg-positive/10 px-2 py-1 min-w-0">
            <div className="flex items-center gap-1 text-[10px] font-medium text-positive">
              <ArrowUpRight className="w-3 h-3 shrink-0" />
              <span>In</span>
            </div>
            <div className="text-[12px] font-semibold tabular-nums text-positive truncate">
              {hidden ? "••••" : `+${inText}`}
            </div>
          </div>

          <div className="rounded-[5px] border border-danger/25 bg-danger/10 px-2 py-1 min-w-0">
            <div className="flex items-center gap-1 text-[10px] font-medium text-danger">
              <ArrowDownRight className="w-3 h-3 shrink-0" />
              <span>Out</span>
            </div>
            <div className="text-[12px] font-semibold tabular-nums text-danger truncate">
              {hidden ? "••••" : `-${outText}`}
            </div>
          </div>
        </div>
      )}

      {(future > 0 || invested > 0) && (
        <div
          className={`grid gap-1.5 ${future > 0 && invested > 0 ? "grid-cols-2" : "grid-cols-1"}`}
        >
          {future > 0 && (
            <div
              className={`rounded-[5px] border border-warm/30 bg-warm/10 px-2 py-1 min-w-0 ${
                invested > 0 ? "flex flex-col" : "flex items-center justify-between gap-2"
              }`}
            >
              <div className="flex items-center gap-1 text-[10px] font-medium text-warm shrink-0">
                <Clock className="w-3 h-3 shrink-0" />
                <span>Next bill</span>
              </div>
              <span className="text-[11px] font-semibold tabular-nums text-warm truncate">
                {hidden ? "••••" : futureText}
              </span>
            </div>
          )}
          {invested > 0 && (
            <div
              className={`rounded-[5px] border border-[#9c89b8]/35 bg-[#9c89b8]/12 px-2 py-1 min-w-0 ${
                future > 0 ? "flex flex-col" : "flex items-center justify-between gap-2"
              }`}
            >
              <div className="flex items-center gap-1 text-[10px] font-medium text-[#b7a4d4] shrink-0">
                <TrendingUp className="w-3 h-3 shrink-0" />
                <span>Invested</span>
              </div>
              <span className="text-[11px] font-semibold tabular-nums text-[#b7a4d4] truncate">
                {hidden ? "••••" : investedText}
              </span>
            </div>
          )}
        </div>
      )}

      {hasIncome && (
        <div className="space-y-1">
          <div className="flex items-center justify-between text-[10px] text-ink-muted tabular-nums">
            <span>
              {spendRatio !== null ? `${Math.round(spendRatio)}% spent` : "No income recorded"}
            </span>
            {savingsRate !== null && !hidden && (
              <span
                className={
                  savingsRate >= 0 ? "text-positive font-medium" : "text-danger font-medium"
                }
              >
                {savingsRate >= 0 ? `${savingsRate}% saved` : `${Math.abs(savingsRate)}% over`}
              </span>
            )}
          </div>
          <div className="h-1.5 w-full rounded-full bg-inset overflow-hidden">
            <div
              className={`h-full rounded-full transition-all ${barTone}`}
              style={{ width: `${barPct}%` }}
            />
          </div>
        </div>
      )}

      <form onSubmit={handleSendEntry} className="flex items-center gap-1.5 pt-0.5">
        <input
          type="text"
          value={entryText}
          onChange={(e) => setEntryText(e.target.value)}
          placeholder="Log with Nebi... e.g. 48.50 mercado"
          aria-label="Log finance entry in plain text"
          className="flex-1 min-w-0 h-7 px-2 rounded-[4px] bg-inset border border-border-subtle text-[11px] text-ink-primary placeholder:text-ink-muted focus:outline-none focus:border-accent"
        />
        <button
          type="submit"
          disabled={!entryText.trim()}
          aria-label="Send entry to Nebi"
          title="Log with Nebi"
          className="h-7 px-2 rounded-[4px] bg-accent text-ink-on-accent text-[11px] font-semibold hover:bg-accent-hover active:scale-[0.98] transition-all inline-flex items-center cursor-pointer disabled:opacity-50"
        >
          <Send className="w-3 h-3" />
        </button>
      </form>
    </div>
  );
}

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

function FinanceHighlightsWidget({ data }: CustomWidgetProps<Record<string, unknown>>) {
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

const financeFrontend: ExtensionFrontendModule = {
  widgets: {
    "finance.balance": FinanceOverviewWidget,
    "finance.highlights": FinanceHighlightsWidget,
  },
};

export default financeFrontend;
