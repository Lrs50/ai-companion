import { useEffect } from "react";
import { Plus, X } from "lucide-react";
import type { CoreWidgetId } from "../../api/client";
import { PixelIcon } from "../../sdk";

interface CardCatalogItem {
  widgetId: CoreWidgetId;
  name: string;
  description: string;
  iconSrc: string;
  defaultW: number;
  defaultH: number;
}

const CORE_CARDS: ReadonlyArray<CardCatalogItem> = [
  {
    widgetId: "core.note",
    name: "Note",
    description: "Plain text notes.",
    iconSrc: "/assets/icons/note.png",
    defaultW: 4,
    defaultH: 3,
  },
  {
    widgetId: "core.checklist",
    name: "Checklist",
    description: "Simple to-do list.",
    iconSrc: "/assets/icons/checklist.png",
    defaultW: 4,
    defaultH: 3,
  },
  {
    widgetId: "core.memory",
    name: "Memory",
    description: "Notes your companion keeps in mind.",
    iconSrc: "/assets/icons/memory.png",
    defaultW: 4,
    defaultH: 3,
  },
];

interface CardCatalogDrawerProps {
  open: boolean;
  activeSpaceName: string;
  onClose: () => void;
  onAddCard: (item: { widgetId: CoreWidgetId; w: number; h: number }) => Promise<void>;
}

export function CardCatalogDrawer({
  open,
  activeSpaceName,
  onClose,
  onAddCard,
}: CardCatalogDrawerProps) {
  useEffect(() => {
    if (!open) {
      return;
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  return (
    <div className="fixed inset-0 flex justify-end" style={{ zIndex: "var(--z-drawer)" }}>
      <div
        className="fixed inset-0"
        style={{ backgroundColor: "var(--color-bg-scrim)" }}
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Extensions & Cards"
        className="relative w-full max-w-[360px] h-full bg-surface border-l border-border-default flex flex-col"
        style={{ boxShadow: "var(--elevation-overlay)" }}
      >
        <div className="px-4 py-3 border-b border-border-subtle flex items-center justify-between">
          <div>
            <h2 className="text-[16px] font-semibold tracking-[-0.015em] text-ink-primary">
              Extensions &amp; Cards
            </h2>
            <p className="text-[12px] text-ink-secondary">
              Adding to <span className="text-ink-primary font-medium">{activeSpaceName}</span>
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close catalog"
            className="w-8 h-8 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover active:scale-[0.98] flex items-center justify-center cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-5">
          <div className="space-y-2.5">
            <h3 className="text-[11px] font-medium tracking-[0.02em] uppercase text-ink-muted">
              Built-in Cards
            </h3>
            {CORE_CARDS.map((item) => (
              <div
                key={item.widgetId}
                className="rounded-[6px] bg-elevated border border-border-default p-3 flex items-start gap-3"
              >
                <PixelIcon src={item.iconSrc} size={32} />
                <div className="flex-1 min-w-0 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[14px] font-semibold tracking-[-0.01em] text-ink-primary">
                      {item.name}
                    </span>
                    <span className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle font-mono text-[11px] text-ink-muted tabular-nums">
                      {item.defaultW}×{item.defaultH}
                    </span>
                  </div>
                  <p className="text-[12px] text-ink-secondary">{item.description}</p>
                  <button
                    type="button"
                    onClick={() =>
                      void onAddCard({
                        widgetId: item.widgetId,
                        w: item.defaultW,
                        h: item.defaultH,
                      })
                    }
                    className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-strong text-ink-primary hover:bg-hover active:scale-[0.98] text-[12px] font-medium inline-flex items-center gap-1 cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Card</span>
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="space-y-2">
            <h3 className="text-[11px] font-medium tracking-[0.02em] uppercase text-ink-muted">
              Extensions
            </h3>
            <div className="rounded-[6px] bg-inset border border-border-subtle p-3 flex items-start gap-3">
              <PixelIcon src="/assets/icons/extensions.png" size={32} />
              <div className="space-y-1">
                <p className="text-[13px] font-medium text-ink-primary">No extensions yet</p>
                <p className="text-[12px] text-ink-muted">
                  Integrations like Hevy and Calendar will show up here.
                </p>
              </div>
            </div>
          </div>
        </div>
      </aside>
    </div>
  );
}
