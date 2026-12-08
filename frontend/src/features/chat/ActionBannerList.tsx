import { Check, RotateCcw } from "lucide-react";
import type { CompanionActionPublic } from "../../api/chat";

export interface ActionBannerListProps {
  actions: CompanionActionPublic[];
  busyActionIds?: Record<string, boolean>;
  compact?: boolean;
  onConfirm: (actionId: string) => Promise<void>;
  onCancel: (actionId: string) => Promise<void>;
  onUndo: (actionId: string) => Promise<void>;
}

export function ActionBannerList({
  actions,
  busyActionIds,
  compact = false,
  onConfirm,
  onCancel,
  onUndo,
}: ActionBannerListProps) {
  if (actions.length === 0) {
    return null;
  }

  return (
    <div className={compact ? "flex flex-col gap-1.5" : "flex flex-col gap-2"}>
      {actions.map((action) => {
        const isBusy = Boolean(busyActionIds?.[action.id]);

        if (action.status === "pending") {
          return (
            <div
              key={action.id}
              className={`rounded-[4px] border ${compact ? "px-2.5 py-2" : "px-3 py-2.5"}`}
              style={{
                backgroundColor: "var(--color-status-danger-muted)",
                borderColor: "var(--color-status-danger)",
              }}
            >
              <p
                className={`font-semibold text-ink-primary leading-[1.4] break-words ${
                  compact ? "text-[12px]" : "text-[13px]"
                }`}
              >
                {action.summary}
              </p>
              <div
                className={
                  compact
                    ? "mt-2 flex flex-col gap-1.5"
                    : "mt-2 flex flex-wrap items-center gap-x-2.5 gap-y-1.5"
                }
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void onConfirm(action.id)}
                    className="rounded-[4px] bg-danger text-ink-on-accent font-semibold px-2.5 py-1 text-[11px] leading-[1.2] hover:opacity-90 active:scale-[0.98] disabled:opacity-45 transition-opacity cursor-pointer disabled:cursor-not-allowed"
                  >
                    Confirm Delete
                  </button>
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void onCancel(action.id)}
                    className="rounded-[4px] bg-surface border border-border-strong text-ink-primary px-2.5 py-1 text-[11px] leading-[1.2] hover:border-border-focus active:scale-[0.98] disabled:opacity-45 transition-colors cursor-pointer disabled:cursor-not-allowed"
                  >
                    Cancel
                  </button>
                </div>
                <span className="text-[11px] text-ink-muted leading-[1.35]">
                  You can still undo this afterward.
                </span>
              </div>
            </div>
          );
        }

        if (action.status === "applied") {
          return (
            <div
              key={action.id}
              className={`rounded-[4px] border flex items-center justify-between gap-2 ${
                compact ? "px-2.5 py-1.5" : "px-3 py-1.5"
              }`}
              style={{
                backgroundColor: "var(--color-status-positive-muted)",
                borderColor: "var(--color-status-positive)",
              }}
            >
              <div className="flex items-center gap-1.5 min-w-0">
                <Check
                  className="w-3.5 h-3.5 shrink-0 text-positive"
                  aria-hidden="true"
                />
                <span className="text-[12px] text-ink-primary leading-[1.35] break-words">
                  {action.summary}
                </span>
              </div>
              {action.can_undo ? (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => void onUndo(action.id)}
                  className="rounded-[4px] bg-inset border border-border-strong text-ink-primary hover:border-border-focus active:scale-[0.98] disabled:opacity-45 px-2 py-0.5 text-[11px] font-medium shrink-0 inline-flex items-center gap-1 transition-colors cursor-pointer disabled:cursor-not-allowed"
                >
                  <RotateCcw className="w-3 h-3" aria-hidden="true" />
                  <span>Undo</span>
                </button>
              ) : null}
            </div>
          );
        }

        if (action.status === "reverted") {
          return (
            <div
              key={action.id}
              className={`rounded-[4px] bg-inset border border-border-subtle text-ink-muted text-[12px] leading-[1.35] break-words ${
                compact ? "px-2.5 py-1.5" : "px-3 py-1.5"
              }`}
            >
              Reverted: {action.summary}
            </div>
          );
        }

        return (
          <div
            key={action.id}
            className={`rounded-[4px] bg-inset border border-border-subtle text-ink-muted text-[12px] leading-[1.35] break-words ${
              compact ? "px-2.5 py-1.5" : "px-3 py-1.5"
            }`}
          >
            Cancelled: {action.summary}
          </div>
        );
      })}
    </div>
  );
}
