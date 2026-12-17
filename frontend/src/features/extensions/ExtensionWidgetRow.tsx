import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Plus } from "lucide-react";
import type { DashboardSpace, WidgetDeclaration } from "../../api";

interface ExtensionWidgetRowProps {
  widget: WidgetDeclaration;
  extensionId: string;
  spaces: DashboardSpace[];
  defaultSpace: DashboardSpace | null;
  placedSpaces: string[];
  onAddWidgetToSpace: (
    spaceId: string,
    item: { widgetId: string; extensionId: string; w: number; h: number },
  ) => Promise<void>;
}

export function ExtensionWidgetRow({
  widget,
  extensionId,
  spaces,
  defaultSpace,
  placedSpaces,
  onAddWidgetToSpace,
}: ExtensionWidgetRowProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const [addedSpaceName, setAddedSpaceName] = useState<string | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) {
      return;
    }
    function handleOutsideClick(event: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    }
    window.addEventListener("mousedown", handleOutsideClick);
    return () => window.removeEventListener("mousedown", handleOutsideClick);
  }, [menuOpen]);

  async function addTo(space: DashboardSpace) {
    setAdding(true);
    setMenuOpen(false);
    try {
      await onAddWidgetToSpace(space.id, {
        widgetId: widget.id,
        extensionId,
        w: widget.default_w,
        h: widget.default_h,
      });
      setAddedSpaceName(space.name);
      window.setTimeout(() => setAddedSpaceName(null), 1800);
    } finally {
      setAdding(false);
    }
  }

  return (
    <div
      className="px-3 py-2 flex items-center justify-between gap-3 hover:bg-hover/40 transition-colors"
      title={widget.description || undefined}
    >
      <div className="flex items-center gap-2 min-w-0">
        <span className="text-[13px] font-medium text-ink-primary truncate">{widget.name}</span>
        {placedSpaces.map((spaceName) => (
          <span
            key={spaceName}
            className="px-1.5 py-0.5 rounded-[3px] bg-inset border border-border-subtle text-[10px] font-medium text-ink-muted shrink-0"
          >
            On {spaceName}
          </span>
        ))}
      </div>

      <div className="relative shrink-0" ref={menuRef}>
        {addedSpaceName ? (
          <span className="h-6 px-2 text-[11px] text-positive inline-flex items-center gap-1">
            <Check className="w-3 h-3" />
            <span>Added</span>
          </span>
        ) : spaces.length <= 1 ? (
          <button
            type="button"
            disabled={adding || !defaultSpace}
            onClick={() => defaultSpace && void addTo(defaultSpace)}
            className="h-6 px-2 rounded-[4px] bg-elevated border border-border-default text-ink-secondary hover:text-ink-primary hover:border-border-strong text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
          >
            <Plus className="w-3 h-3" />
            <span>Add</span>
          </button>
        ) : (
          <button
            type="button"
            disabled={adding}
            onClick={() => setMenuOpen((prev) => !prev)}
            className="h-6 px-2 rounded-[4px] bg-elevated border border-border-default text-ink-secondary hover:text-ink-primary hover:border-border-strong text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
          >
            <Plus className="w-3 h-3" />
            <span>{placedSpaces.length > 0 ? "Add" : `Add to ${defaultSpace?.name ?? "tab"}`}</span>
            <ChevronDown className="w-3 h-3 text-ink-muted" />
          </button>
        )}

        {menuOpen && spaces.length > 1 && (
          <div
            className="absolute right-0 mt-1 w-40 rounded-[6px] bg-elevated border border-border-default py-1 z-30"
            style={{ boxShadow: "var(--elevation-overlay)" }}
          >
            {spaces.map((space) => {
              const alreadyOn = placedSpaces.includes(space.name);
              return (
                <button
                  key={space.id}
                  type="button"
                  onClick={() => void addTo(space)}
                  className="w-full px-2.5 py-1.5 text-left text-[12px] text-ink-primary hover:bg-hover flex items-center justify-between gap-2 cursor-pointer"
                >
                  <span className="truncate">{space.name}</span>
                  {alreadyOn && <Check className="w-3 h-3 text-positive shrink-0" />}
                </button>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
