import { type FormEvent, useState } from "react";
import {
  Check,
  LogOut,
  Pencil,
  Plus,
  RefreshCw,
  Settings,
  SlidersHorizontal,
  Trash2,
  X,
} from "lucide-react";
import type { DashboardSpace, User } from "../../api/client";
import { PixelIcon } from "../../sdk";
import { formatMinutesHHMM } from "../skyline/celestial";

interface TopBarProps {
  user: User;
  activeView?: "dashboard" | "chat" | "extensions";
  onSelectView?: (view: "dashboard" | "chat" | "extensions") => void;
  companionName?: string;
  spaces: DashboardSpace[];
  activeSpaceId: string | null;
  onSelectSpace: (spaceId: string) => void;
  onCreateSpace: (name: string) => Promise<void>;
  onRenameSpace: (spaceId: string, name: string) => Promise<void>;
  onDeleteSpace: (spaceId: string) => Promise<void>;
  minutesOfDay: number;
  isPreviewTime: boolean;
  customizeMode: boolean;
  onToggleCustomize: () => void;
  hasSyncableExtensions?: boolean;
  syncingExtensions?: boolean;
  onSyncAllExtensions?: () => void;
  onOpenCatalog: () => void;
  onOpenSettings: () => void;
  onLogout: () => void;
}

export function TopBar({
  user,
  activeView = "dashboard",
  onSelectView,
  companionName,
  spaces,
  activeSpaceId,
  onSelectSpace,
  onCreateSpace,
  onRenameSpace,
  onDeleteSpace,
  minutesOfDay,
  isPreviewTime,
  customizeMode,
  onToggleCustomize,
  hasSyncableExtensions = false,
  syncingExtensions = false,
  onSyncAllExtensions,
  onOpenCatalog,
  onOpenSettings,
  onLogout,
}: TopBarProps) {
  const [creatingTab, setCreatingTab] = useState(false);
  const [newTabName, setNewTabName] = useState("");
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [tabError, setTabError] = useState<string | null>(null);

  const isDashboard = activeView === "dashboard";
  const brandTitle = companionName?.trim() || "AI Companion";

  async function submitCreate(event: FormEvent) {
    event.preventDefault();
    const trimmed = newTabName.trim();
    if (!trimmed) {
      return;
    }
    setTabError(null);
    try {
      await onCreateSpace(trimmed);
      setNewTabName("");
      setCreatingTab(false);
    } catch (err: unknown) {
      setTabError(err instanceof Error ? err.message : "Could not create tab");
    }
  }

  async function submitRename(event: FormEvent, spaceId: string) {
    event.preventDefault();
    const trimmed = renameValue.trim();
    if (!trimmed) {
      setRenamingId(null);
      return;
    }
    setTabError(null);
    try {
      await onRenameSpace(spaceId, trimmed);
      setRenamingId(null);
    } catch (err: unknown) {
      setTabError(err instanceof Error ? err.message : "Could not rename tab");
    }
  }

  return (
    <header
      className="w-full bg-surface border-b border-border-subtle px-3 flex items-center justify-between gap-3 shrink-0 select-none"
      style={{
        height: "var(--space-topbar-height)",
        zIndex: "var(--z-topbar)",
      }}
    >
      <div className="flex items-center gap-3 min-w-0 h-full">
        <div className="flex items-center gap-2.5 shrink-0">
          <PixelIcon src="/assets/icons/cat_mini.png" size={40} />
          <span className="text-[15px] font-semibold tracking-[-0.01em] text-ink-primary hidden sm:inline whitespace-nowrap">
            {brandTitle}
          </span>
        </div>

        <div className="h-4 w-[1px] bg-border-subtle shrink-0" aria-hidden="true" />

        <nav className="flex items-center gap-0.5 h-full shrink-0" aria-label="Views">
          <button
            type="button"
            onClick={() => onSelectView?.("dashboard")}
            aria-current={isDashboard ? "page" : undefined}
            className={`h-full px-2.5 border-b-2 text-[13px] font-medium flex items-center whitespace-nowrap transition-colors cursor-pointer ${
              isDashboard
                ? "border-accent text-ink-primary"
                : "border-transparent text-ink-secondary hover:text-ink-primary"
            }`}
          >
            Dashboard
          </button>
          <button
            type="button"
            onClick={() => onSelectView?.("chat")}
            aria-current={activeView === "chat" ? "page" : undefined}
            className={`h-full px-2.5 border-b-2 text-[13px] font-medium flex items-center whitespace-nowrap transition-colors cursor-pointer ${
              activeView === "chat"
                ? "border-accent text-ink-primary"
                : "border-transparent text-ink-secondary hover:text-ink-primary"
            }`}
          >
            Chat
          </button>
          <button
            type="button"
            onClick={() => onSelectView?.("extensions")}
            aria-current={activeView === "extensions" ? "page" : undefined}
            className={`h-full px-2.5 border-b-2 text-[13px] font-medium flex items-center whitespace-nowrap transition-colors cursor-pointer ${
              activeView === "extensions"
                ? "border-accent text-ink-primary"
                : "border-transparent text-ink-secondary hover:text-ink-primary"
            }`}
          >
            Extensions
          </button>
        </nav>

        {isDashboard && (
          <>
            <div className="h-4 w-[1px] bg-border-subtle shrink-0" aria-hidden="true" />

            <nav className="flex items-center gap-1 h-full overflow-x-auto" aria-label="Workspaces">
              {spaces.map((space) => {
                const isActive = space.id === activeSpaceId;
                if (renamingId === space.id) {
                  return (
                    <form
                      key={space.id}
                      onSubmit={(e) => void submitRename(e, space.id)}
                      className="flex items-center gap-1"
                    >
                      <input
                        type="text"
                        value={renameValue}
                        onChange={(e) => setRenameValue(e.target.value)}
                        maxLength={40}
                        autoFocus
                        aria-label="Rename workspace"
                        className="h-6 w-28 px-1.5 rounded-[4px] bg-inset border border-border-focus text-[12px] text-ink-primary focus:outline-none"
                      />
                      <button
                        type="submit"
                        aria-label="Save workspace name"
                        className="w-6 h-6 rounded-[4px] text-positive hover:bg-hover flex items-center justify-center cursor-pointer"
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setRenamingId(null)}
                        aria-label="Cancel rename"
                        className="w-6 h-6 rounded-[4px] text-ink-muted hover:bg-hover flex items-center justify-center cursor-pointer"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </form>
                  );
                }

                return (
                  <div
                    key={space.id}
                    className={`group h-full flex items-center gap-1 px-2 border-b-2 transition-colors ${
                      isActive
                        ? "border-accent text-ink-primary"
                        : "border-transparent text-ink-secondary hover:text-ink-primary"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectSpace(space.id)}
                      onDoubleClick={() => {
                        setRenamingId(space.id);
                        setRenameValue(space.name);
                      }}
                      className="text-[13px] font-medium cursor-pointer whitespace-nowrap"
                    >
                      {space.name}
                    </button>
                    {customizeMode && (
                      <span className="flex items-center gap-0.5 ml-0.5">
                        <button
                          type="button"
                          onClick={() => {
                            setRenamingId(space.id);
                            setRenameValue(space.name);
                          }}
                          aria-label={`Rename ${space.name}`}
                          title="Rename workspace"
                          className="w-5 h-5 rounded-[4px] text-ink-muted hover:text-ink-primary hover:bg-hover flex items-center justify-center cursor-pointer"
                        >
                          <Pencil className="w-3 h-3" />
                        </button>
                        {spaces.length > 1 && (
                          <button
                            type="button"
                            onClick={() => void onDeleteSpace(space.id)}
                            aria-label={`Delete ${space.name}`}
                            title="Delete workspace"
                            className="w-5 h-5 rounded-[4px] text-ink-muted hover:text-danger hover:bg-hover flex items-center justify-center cursor-pointer"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        )}
                      </span>
                    )}
                  </div>
                );
              })}

              {creatingTab ? (
                <form onSubmit={(e) => void submitCreate(e)} className="flex items-center gap-1 pl-1">
                  <input
                    type="text"
                    value={newTabName}
                    onChange={(e) => setNewTabName(e.target.value)}
                    placeholder="Tab name"
                    maxLength={40}
                    autoFocus
                    aria-label="New workspace name"
                    className="h-6 w-28 px-1.5 rounded-[4px] bg-inset border border-border-focus text-[12px] text-ink-primary placeholder:text-ink-muted focus:outline-none"
                  />
                  <button
                    type="submit"
                    aria-label="Create workspace"
                    className="w-6 h-6 rounded-[4px] text-positive hover:bg-hover flex items-center justify-center cursor-pointer"
                  >
                    <Check className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setCreatingTab(false);
                      setNewTabName("");
                      setTabError(null);
                    }}
                    aria-label="Cancel new workspace"
                    className="w-6 h-6 rounded-[4px] text-ink-muted hover:bg-hover flex items-center justify-center cursor-pointer"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </form>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    setCreatingTab(true);
                    setTabError(null);
                  }}
                  aria-label="New workspace tab"
                  title="New workspace tab"
                  className="w-7 h-7 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover active:scale-[0.98] flex items-center justify-center transition-colors cursor-pointer shrink-0"
                >
                  <Plus className="w-3.5 h-3.5" />
                </button>
              )}
            </nav>

            {tabError && (
              <span className="text-[11px] text-danger whitespace-nowrap" role="alert">
                {tabError}
              </span>
            )}
          </>
        )}
      </div>

      <div className="flex items-center gap-1.5 shrink-0">
        <span
          className="px-2 py-0.5 rounded-[2px] bg-inset border border-border-subtle font-mono text-[11px] font-medium text-ink-secondary tabular-nums flex items-center gap-1.5"
          title={isPreviewTime ? "Preview time active in Settings" : "Local time"}
        >
          <span>{formatMinutesHHMM(minutesOfDay)}</span>
          {isPreviewTime && <span className="text-accent">PREVIEW</span>}
        </span>

        {(isDashboard || activeView === "extensions") &&
          hasSyncableExtensions &&
          onSyncAllExtensions && (
            <button
              type="button"
              onClick={onSyncAllExtensions}
              disabled={syncingExtensions}
              aria-label="Sync all extensions"
              title="Sync all enabled extensions"
              className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-strong text-ink-primary hover:bg-hover active:scale-[0.98] text-[12px] font-medium flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-60"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${syncingExtensions ? "animate-spin" : ""}`} />
              <span>{syncingExtensions ? "Syncing..." : "Sync all"}</span>
            </button>
          )}

        {isDashboard && (
          <>
            <button
              type="button"
              onClick={onOpenCatalog}
              className="h-7 px-2.5 rounded-[4px] bg-accent text-ink-on-accent font-semibold text-[12px] hover:bg-accent-hover active:scale-[0.98] flex items-center gap-1 transition-all cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Add Card</span>
            </button>

            <button
              type="button"
              onClick={onToggleCustomize}
              aria-pressed={customizeMode}
              className={`h-7 px-2.5 rounded-[4px] border text-[12px] font-medium active:scale-[0.98] flex items-center gap-1.5 transition-colors cursor-pointer ${
                customizeMode
                  ? "border-accent text-accent"
                  : "bg-surface border-border-strong text-ink-primary hover:bg-hover"
              }`}
              style={customizeMode ? { backgroundColor: "var(--color-accent-muted)" } : undefined}
            >
              <SlidersHorizontal className="w-3.5 h-3.5" />
              <span>{customizeMode ? "Done" : "Customize"}</span>
            </button>
          </>
        )}

        <button
          type="button"
          onClick={onOpenSettings}
          aria-label="Settings"
          title="Settings"
          className="w-7 h-7 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover active:scale-[0.98] flex items-center justify-center transition-colors cursor-pointer"
        >
          <Settings className="w-4 h-4" />
        </button>

        <button
          type="button"
          onClick={onLogout}
          aria-label={`Sign out (${user.display_name})`}
          title={`Sign out (${user.display_name})`}
          className="w-7 h-7 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover active:scale-[0.98] flex items-center justify-center transition-colors cursor-pointer"
        >
          <LogOut className="w-4 h-4" />
        </button>
      </div>
    </header>
  );
}
