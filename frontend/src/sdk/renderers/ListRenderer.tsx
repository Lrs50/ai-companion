import type { BadgeTone, ListWidgetPayload } from "../types";

const BADGE_STYLES: Record<BadgeTone, { color: string; bg: string; border: string }> = {
  neutral: {
    color: "var(--color-text-secondary)",
    bg: "var(--color-bg-inset)",
    border: "var(--color-border-subtle)",
  },
  positive: {
    color: "var(--color-status-positive)",
    bg: "var(--color-status-positive-muted)",
    border: "transparent",
  },
  warm: {
    color: "var(--color-status-warm)",
    bg: "var(--color-status-warm-muted)",
    border: "transparent",
  },
  danger: {
    color: "var(--color-status-danger)",
    bg: "var(--color-status-danger-muted)",
    border: "transparent",
  },
};

export function ListRenderer({ data }: { data: ListWidgetPayload }) {
  const items = data.items ?? [];

  return (
    <ul className="flex-1 min-h-0 overflow-y-auto divide-y divide-border-subtle pr-0.5">
      {items.map((item) => {
        const badgeStyle = BADGE_STYLES[item.badge_tone ?? "neutral"];
        return (
          <li
            key={item.id}
            className="py-1.5 first:pt-0 last:pb-0 flex items-center justify-between gap-2"
          >
            <div className="min-w-0 flex-1">
              {item.href ? (
                <a
                  href={item.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block text-[13px] leading-[1.35] text-ink-primary hover:text-accent transition-colors truncate"
                >
                  {item.title}
                </a>
              ) : (
                <div className="text-[13px] leading-[1.35] text-ink-primary truncate">
                  {item.title}
                </div>
              )}
              {item.subtitle && (
                <div className="text-[11px] text-ink-secondary truncate tabular-nums">
                  {item.subtitle}
                </div>
              )}
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              {item.badge && (
                <span
                  className="px-1.5 py-0.5 rounded-[2px] text-[11px] font-medium tracking-[0.02em] border"
                  style={{
                    color: badgeStyle.color,
                    backgroundColor: badgeStyle.bg,
                    borderColor: badgeStyle.border,
                  }}
                >
                  {item.badge}
                </span>
              )}
              {item.meta && (
                <span className="text-[11px] text-ink-muted tabular-nums">{item.meta}</span>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
