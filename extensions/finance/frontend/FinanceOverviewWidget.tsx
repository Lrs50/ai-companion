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
import type { CustomWidgetProps } from "@sdk";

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
  const action = remap ? "Re-inspect" : "Inspect";
  return `${action} my finance sheet${target}, map all sections (income, spending, upcoming bills, investments, balances, any dated log tab, and extra highlights), and save the updated blueprint so my dashboard stays synced.`;
}

export function FinanceOverviewWidget({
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
