import { MessageSquare, ThumbsDown, X } from "lucide-react";
import type { CompanionNudgePayload, EventOutcome } from "../../api";
import type { CompanionManifest } from "../companion/types";

export interface NudgeToastProps {
  nudge: CompanionNudgePayload;
  manifest: CompanionManifest | null;
  busy?: boolean;
  onReply: (nudge: CompanionNudgePayload) => void;
  onFeedback: (eventId: string, outcome: EventOutcome) => void;
}

export function NudgeToast({
  nudge,
  manifest,
  busy = false,
  onReply,
  onFeedback,
}: NudgeToastProps) {
  const portraitPath = manifest?.portraits.alert ?? manifest?.portraits.idle ?? null;
  const portraitSrc =
    manifest && portraitPath
      ? `/api/companions/${encodeURIComponent(manifest.id)}/assets/${portraitPath}`
      : "/assets/icons/cat_mini.png";

  return (
    <aside
      role="status"
      aria-live="polite"
      aria-label={`Check-in from ${nudge.companion_name}`}
      className="fixed top-[60px] right-4 w-[344px] max-w-[calc(100vw-2rem)] rounded-[6px] bg-elevated border border-border-strong overflow-hidden"
      style={{
        zIndex: "var(--z-toast)",
        boxShadow: "var(--elevation-toast)",
        borderTop: "2px solid var(--color-accent-primary)",
      }}
    >
      <div className="p-3 space-y-2.5">
        <div className="flex items-start gap-2.5">
          <div className="w-9 h-9 rounded-[4px] bg-surface border border-border-default flex items-center justify-center shrink-0 overflow-hidden mt-0.5">
            <img
              src={portraitSrc}
              alt=""
              width={32}
              height={32}
              className="w-8 h-8 pixelated object-contain"
            />
          </div>

          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="text-[12px] font-semibold text-ink-primary truncate">
                  {nudge.companion_name}
                </span>
                {nudge.card_title && (
                  <span className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-[10px] font-medium text-ink-muted truncate max-w-[140px]">
                    {nudge.card_title}
                  </span>
                )}
              </div>

              <button
                type="button"
                disabled={busy}
                onClick={() => onFeedback(nudge.event_id, "dismissed")}
                aria-label="Dismiss reminder"
                className="w-6 h-6 rounded-[4px] text-ink-muted hover:text-ink-primary hover:bg-hover flex items-center justify-center shrink-0 cursor-pointer disabled:opacity-45"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>

            <p className="text-[13px] leading-[1.45] text-ink-primary break-words">
              {nudge.message}
            </p>
          </div>
        </div>

        <div className="flex items-center justify-between gap-2 pt-2 border-t border-border-subtle">
          <button
            type="button"
            disabled={busy}
            onClick={() => onFeedback(nudge.event_id, "less_like_this")}
            className="h-7 px-2 rounded-[4px] text-[11px] font-medium text-ink-muted hover:text-ink-primary hover:bg-hover inline-flex items-center gap-1 transition-colors cursor-pointer disabled:opacity-45"
          >
            <ThumbsDown className="w-3 h-3" />
            <span>Less like this</span>
          </button>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={busy}
              onClick={() => onFeedback(nudge.event_id, "dismissed")}
              className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-default text-[12px] font-medium text-ink-secondary hover:text-ink-primary hover:bg-hover transition-colors cursor-pointer disabled:opacity-45"
            >
              Dismiss
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onReply(nudge)}
              className="h-7 px-2.5 rounded-[4px] bg-accent text-ink-on-accent font-semibold text-[12px] hover:bg-accent-hover active:scale-[0.98] inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-45"
            >
              <MessageSquare className="w-3 h-3" />
              <span>Reply</span>
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
}
