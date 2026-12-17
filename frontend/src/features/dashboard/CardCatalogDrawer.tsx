import { useEffect, useMemo, useState } from "react";
import { ArrowRight, ChevronDown, ChevronRight, Plus, Search, Settings, X } from "lucide-react";
import type { CoreWidgetId, ExtensionCatalogItem } from "../../api";
import { PixelIcon } from "../../sdk";

interface CoreCardItem {
  widgetId: CoreWidgetId;
  name: string;
  iconSrc: string;
  defaultW: number;
  defaultH: number;
}

const CORE_CARDS: ReadonlyArray<CoreCardItem> = [
  {
    widgetId: "core.note",
    name: "Note",
    iconSrc: "/assets/icons/note.png",
    defaultW: 4,
    defaultH: 3,
  },
  {
    widgetId: "core.checklist",
    name: "Checklist",
    iconSrc: "/assets/icons/checklist.png",
    defaultW: 4,
    defaultH: 3,
  },
  {
    widgetId: "core.memory",
    name: "Memory",
    iconSrc: "/assets/icons/memory.png",
    defaultW: 4,
    defaultH: 3,
  },
];

interface CardCatalogDrawerProps {
  open: boolean;
  activeSpaceName: string;
  extensions: ExtensionCatalogItem[];
  onClose: () => void;
  onManageExtensions: (extensionId?: string) => void;
  onAddCard: (item: {
    widgetId: string;
    extensionId?: string | null;
    w: number;
    h: number;
  }) => Promise<void>;
}

export function CardCatalogDrawer({
  open,
  activeSpaceName,
  extensions,
  onClose,
  onManageExtensions,
  onAddCard,
}: CardCatalogDrawerProps) {
  const [query, setQuery] = useState("");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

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

  const needle = query.trim().toLowerCase();

  const filteredCore = useMemo(() => {
    if (!needle) {
      return CORE_CARDS;
    }
    return CORE_CARDS.filter((item) => item.name.toLowerCase().includes(needle));
  }, [needle]);

  const { readyExtensions, needsActionExtensions } = useMemo(() => {
    const ready: Array<{ item: ExtensionCatalogItem; matchingWidgets: ExtensionCatalogItem["manifest"]["widgets"] }> = [];
    const needsAction: ExtensionCatalogItem[] = [];

    for (const item of extensions) {
      const hasError = item.state.sync_status === "error";
      const isUsable = item.state.enabled && !hasError && item.manifest.widgets.length > 0;
      const nameMatches = item.manifest.name.toLowerCase().includes(needle);
      const matchingWidgets = needle
        ? item.manifest.widgets.filter(
            (w) =>
              nameMatches ||
              w.name.toLowerCase().includes(needle) ||
              w.description.toLowerCase().includes(needle),
          )
        : item.manifest.widgets;

      if (isUsable) {
        if (!needle || matchingWidgets.length > 0) {
          ready.push({ item, matchingWidgets });
        }
      } else if (!needle || nameMatches) {
        needsAction.push(item);
      }
    }
    return { readyExtensions: ready, needsActionExtensions: needsAction };
  }, [extensions, needle]);

  if (!open) {
    return null;
  }

  function toggleExpanded(extensionId: string) {
    setExpandedIds((prev) => ({ ...prev, [extensionId]: !prev[extensionId] }));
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
        aria-label="Add Card"
        className="relative w-full max-w-[296px] h-full bg-surface border-l border-border-default flex flex-col"
        style={{ boxShadow: "var(--elevation-overlay)" }}
      >
        <div className="px-3.5 py-2.5 border-b border-border-subtle flex items-center justify-between gap-2">
          <div className="min-w-0">
            <h2 className="text-[14px] font-semibold tracking-[-0.01em] text-ink-primary truncate">
              Add Card
            </h2>
            <p className="text-[11px] text-ink-muted truncate">to {activeSpaceName}</p>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={() => onManageExtensions()}
              className="h-6 px-2 rounded-[4px] text-[11px] font-medium text-ink-secondary hover:text-ink-primary hover:bg-hover inline-flex items-center gap-1 cursor-pointer"
            >
              <span>Manage</span>
              <ArrowRight className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close catalog"
              className="w-6 h-6 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center justify-center cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        <div className="px-3.5 py-2.5 border-b border-border-subtle">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search widgets..."
              aria-label="Search widgets"
              className="w-full h-7 pl-8 pr-6 rounded-[4px] bg-inset border border-border-default focus:border-border-focus focus:outline-none text-[12px] text-ink-primary placeholder:text-ink-muted"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                aria-label="Clear search"
                className="absolute right-1.5 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink-primary cursor-pointer"
              >
                <X className="w-3 h-3" />
              </button>
            )}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-3.5 py-3 space-y-4">
          {filteredCore.length > 0 && (
            <section className="space-y-1.5">
              <h3 className="text-[10px] font-semibold tracking-[0.04em] uppercase text-ink-muted px-0.5">
                Core
              </h3>
              <div className="rounded-[6px] bg-elevated/60 border border-border-default divide-y divide-border-subtle">
                {filteredCore.map((item) => (
                  <div
                    key={item.widgetId}
                    className="px-2.5 py-1.5 flex items-center justify-between gap-2 hover:bg-hover/50 transition-colors"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <PixelIcon src={item.iconSrc} size={24} />
                      <span className="text-[12.5px] font-medium text-ink-primary truncate">
                        {item.name}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        void onAddCard({
                          widgetId: item.widgetId,
                          w: item.defaultW,
                          h: item.defaultH,
                        })
                      }
                      className="h-6 px-2 rounded-[4px] text-[11px] font-medium text-accent hover:bg-hover inline-flex items-center gap-0.5 shrink-0 cursor-pointer"
                    >
                      <Plus className="w-3 h-3" />
                      <span>Add</span>
                    </button>
                  </div>
                ))}
              </div>
            </section>
          )}

          {(readyExtensions.length > 0 || needsActionExtensions.length > 0) && (
            <section className="space-y-1.5">
              <h3 className="text-[10px] font-semibold tracking-[0.04em] uppercase text-ink-muted px-0.5">
                Extensions
              </h3>

              {readyExtensions.length > 0 && (
                <div className="rounded-[6px] bg-elevated/60 border border-border-default divide-y divide-border-subtle">
                  {readyExtensions.map(({ item, matchingWidgets }) => {
                    const isExpanded = needle.length > 0 || Boolean(expandedIds[item.manifest.id]);
                    const iconSrc = `${item.asset_base_url}/${item.manifest.pixel_icon.replace(/^assets\//, "")}`;

                    return (
                      <div key={item.manifest.id}>
                        <div className="px-2.5 py-2 flex items-center justify-between gap-1.5 hover:bg-hover/50 transition-colors">
                          <button
                            type="button"
                            onClick={() => toggleExpanded(item.manifest.id)}
                            aria-expanded={isExpanded}
                            className="flex-1 flex items-center gap-2 min-w-0 text-left cursor-pointer"
                          >
                            {isExpanded ? (
                              <ChevronDown className="w-3.5 h-3.5 text-ink-muted shrink-0" />
                            ) : (
                              <ChevronRight className="w-3.5 h-3.5 text-ink-muted shrink-0" />
                            )}
                            <PixelIcon src={iconSrc} size={24} />
                            <span className="text-[12.5px] font-medium text-ink-primary truncate">
                              {item.manifest.name}
                            </span>
                            <span
                              className="w-1.5 h-1.5 rounded-full shrink-0"
                              style={{ backgroundColor: "var(--color-status-positive)" }}
                            />
                          </button>

                          <button
                            type="button"
                            onClick={() => onManageExtensions(item.manifest.id)}
                            title={`Configure ${item.manifest.name}`}
                            aria-label={`Configure ${item.manifest.name}`}
                            className="w-6 h-6 rounded-[4px] text-ink-muted hover:text-ink-primary hover:bg-hover flex items-center justify-center shrink-0 cursor-pointer"
                          >
                            <Settings className="w-3.5 h-3.5" />
                          </button>
                        </div>

                        {isExpanded && (
                          <div className="border-t border-border-subtle bg-inset/50 divide-y divide-border-subtle/70">
                            {matchingWidgets.map((widget) => (
                              <div
                                key={widget.id}
                                title={widget.description || undefined}
                                className="pl-7 pr-2.5 py-1.5 flex items-center justify-between gap-2 hover:bg-hover/40 transition-colors"
                              >
                                <span className="text-[12px] text-ink-secondary truncate">
                                  {widget.name}
                                </span>
                                <button
                                  type="button"
                                  onClick={() =>
                                    void onAddCard({
                                      widgetId: widget.id,
                                      extensionId: item.manifest.id,
                                      w: widget.default_w,
                                      h: widget.default_h,
                                    })
                                  }
                                  className="h-6 px-2 rounded-[4px] text-[11px] font-medium text-accent hover:bg-hover inline-flex items-center gap-0.5 shrink-0 cursor-pointer"
                                >
                                  <Plus className="w-3 h-3" />
                                  <span>Add</span>
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {needsActionExtensions.length > 0 && (
                <div className="rounded-[6px] bg-elevated/40 border border-border-default divide-y divide-border-subtle">
                  {needsActionExtensions.map((item) => {
                    const iconSrc = `${item.asset_base_url}/${item.manifest.pixel_icon.replace(/^assets\//, "")}`;
                    const isError = item.state.sync_status === "error";

                    return (
                      <div
                        key={item.manifest.id}
                        className="px-2.5 py-1.5 flex items-center justify-between gap-2 hover:bg-hover/40 transition-colors"
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <PixelIcon src={iconSrc} size={24} />
                          <span className="text-[12px] text-ink-secondary truncate">
                            {item.manifest.name}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded-[3px] text-[10px] font-medium shrink-0 ${
                              isError ? "text-danger" : "text-ink-muted bg-inset"
                            }`}
                            style={
                              isError
                                ? { backgroundColor: "var(--color-status-danger-muted)" }
                                : undefined
                            }
                          >
                            {isError ? "Error" : item.state.enabled ? "No widgets" : "Off"}
                          </span>
                        </div>

                        <button
                          type="button"
                          onClick={() => onManageExtensions(item.manifest.id)}
                          className="text-[11px] font-medium text-accent hover:underline inline-flex items-center gap-0.5 shrink-0 cursor-pointer"
                        >
                          <span>{isError ? "Fix" : "Set up"}</span>
                          <ArrowRight className="w-3 h-3" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          )}

          {filteredCore.length === 0 &&
            readyExtensions.length === 0 &&
            needsActionExtensions.length === 0 && (
              <p className="py-6 text-center text-[12px] text-ink-muted">No matching widgets.</p>
            )}
        </div>
      </aside>
    </div>
  );
}
