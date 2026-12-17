import { useMemo, useState } from "react";
import { Search, X } from "lucide-react";
import type { DashboardSpace, ExtensionCatalogItem } from "../../api";
import { PixelIcon } from "../../sdk";
import { ExtensionDetailPane } from "./ExtensionDetailPane";

interface ExtensionsPageProps {
  extensions: ExtensionCatalogItem[];
  companionName: string;
  spaces: DashboardSpace[];
  activeSpaceId: string | null;
  placedSpacesByWidgetId: Record<string, string[]>;
  selectedExtensionId: string | null;
  onSelectExtension: (extensionId: string) => void;
  oauthNotice?: string | null;
  onDismissOAuthNotice?: () => void;
  onExtensionsChanged: () => Promise<void>;
  onAddWidgetToSpace: (
    spaceId: string,
    item: { widgetId: string; extensionId: string; w: number; h: number },
  ) => Promise<void>;
  onAskCompanion: (prompt: string) => void;
}

function formatCompactAge(iso: string | null): string | null {
  if (!iso) {
    return null;
  }
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) {
    return null;
  }
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) {
    return "now";
  }
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) {
    return `${mins}m`;
  }
  const hours = Math.floor(mins / 60);
  if (hours < 24) {
    return `${hours}h`;
  }
  const days = Math.floor(hours / 24);
  return `${days}d`;
}

function isActiveExtension(item: ExtensionCatalogItem): boolean {
  return item.state.enabled || item.state.oauth_connected;
}

export function ExtensionsPage({
  extensions,
  companionName,
  spaces,
  activeSpaceId,
  placedSpacesByWidgetId,
  selectedExtensionId,
  onSelectExtension,
  oauthNotice,
  onDismissOAuthNotice,
  onExtensionsChanged,
  onAddWidgetToSpace,
  onAskCompanion,
}: ExtensionsPageProps) {
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) {
      return extensions;
    }
    return extensions.filter(
      (item) =>
        item.manifest.name.toLowerCase().includes(needle) ||
        item.manifest.description.toLowerCase().includes(needle) ||
        item.manifest.widgets.some((w) => w.name.toLowerCase().includes(needle)),
    );
  }, [extensions, query]);

  const activeItems = useMemo(() => filtered.filter(isActiveExtension), [filtered]);
  const availableItems = useMemo(
    () => filtered.filter((item) => !isActiveExtension(item)),
    [filtered],
  );

  const resolvedSelected = useMemo(() => {
    if (selectedExtensionId) {
      const exact = extensions.find((item) => item.manifest.id === selectedExtensionId);
      if (exact) {
        return exact;
      }
    }
    return activeItems[0] ?? availableItems[0] ?? extensions[0] ?? null;
  }, [activeItems, availableItems, extensions, selectedExtensionId]);

  const defaultSpace =
    spaces.find((space) => space.id === activeSpaceId) ?? spaces[0] ?? null;

  function renderRailItem(item: ExtensionCatalogItem) {
    const selected = resolvedSelected?.manifest.id === item.manifest.id;
    const iconSrc = `${item.asset_base_url}/${item.manifest.pixel_icon.replace(/^assets\//, "")}`;
    const age = formatCompactAge(item.state.last_synced_at);
    const isError = item.state.sync_status === "error";
    const isConnected = isActiveExtension(item);

    let statusText = "";
    if (isError) {
      statusText = "Error";
    } else if (isConnected && !item.state.enabled) {
      statusText = "Paused";
    } else if (isConnected && age) {
      statusText = age;
    }

    return (
      <button
        key={item.manifest.id}
        type="button"
        onClick={() => onSelectExtension(item.manifest.id)}
        className={`w-full px-2.5 py-2 rounded-[4px] flex items-center justify-between gap-2 text-left transition-colors cursor-pointer border-l-2 ${
          selected
            ? "border-accent text-ink-primary"
            : "border-transparent text-ink-secondary hover:bg-hover hover:text-ink-primary"
        }`}
        style={selected ? { backgroundColor: "var(--color-accent-muted)" } : undefined}
      >
        <div className="flex items-center gap-2 min-w-0">
          <PixelIcon src={iconSrc} size={24} />
          <span className="text-[12.5px] font-medium truncate">{item.manifest.name}</span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {statusText && (
            <span
              className={`text-[10.5px] tabular-nums ${
                isError ? "text-danger font-medium" : "text-ink-muted"
              }`}
            >
              {statusText}
            </span>
          )}
          <span
            className="w-2 h-2 rounded-full shrink-0"
            style={{
              backgroundColor: isError
                ? "var(--color-status-danger)"
                : isConnected && item.state.enabled
                  ? "var(--color-status-positive)"
                  : "transparent",
              border:
                isError || (isConnected && item.state.enabled)
                  ? "none"
                  : "1.5px solid var(--color-text-muted)",
            }}
          />
        </div>
      </button>
    );
  }

  return (
    <div className="flex-1 flex min-h-0 overflow-hidden bg-canvas">
      <aside className="w-[224px] shrink-0 bg-surface border-r border-border-subtle flex flex-col min-h-0">
        <div className="p-2.5 border-b border-border-subtle">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search..."
              aria-label="Search extensions"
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

        <div className="flex-1 overflow-y-auto p-2 space-y-3">
          {activeItems.length > 0 && (
            <div className="space-y-0.5">
              <div className="px-2 py-1 text-[10px] font-semibold tracking-[0.04em] uppercase text-ink-muted">
                Active ({activeItems.length})
              </div>
              {activeItems.map(renderRailItem)}
            </div>
          )}

          {availableItems.length > 0 && (
            <div className="space-y-0.5">
              <div className="px-2 py-1 text-[10px] font-semibold tracking-[0.04em] uppercase text-ink-muted">
                Available ({availableItems.length})
              </div>
              {availableItems.map(renderRailItem)}
            </div>
          )}

          {filtered.length === 0 && (
            <p className="px-2 py-4 text-[12px] text-ink-muted text-center">
              No matching extensions.
            </p>
          )}
        </div>
      </aside>

      <main className="flex-1 min-w-0 overflow-y-auto">
        {resolvedSelected ? (
          <ExtensionDetailPane
            key={resolvedSelected.manifest.id}
            item={resolvedSelected}
            companionName={companionName}
            spaces={spaces}
            defaultSpace={defaultSpace}
            placedSpacesByWidgetId={placedSpacesByWidgetId}
            oauthNotice={oauthNotice}
            onDismissOAuthNotice={onDismissOAuthNotice}
            onExtensionsChanged={onExtensionsChanged}
            onAddWidgetToSpace={onAddWidgetToSpace}
            onAskCompanion={onAskCompanion}
          />
        ) : (
          <div className="h-full flex items-center justify-center text-[13px] text-ink-muted">
            No extensions installed.
          </div>
        )}
      </main>
    </div>
  );
}
