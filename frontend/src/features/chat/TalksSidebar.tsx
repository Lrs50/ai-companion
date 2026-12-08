import { type FormEvent, useMemo, useState } from "react";
import { Check, PanelLeftClose, Pencil, Plus, Search, Trash2, X } from "lucide-react";
import type { ChatThread } from "../../api/chat";

export interface TalksSidebarProps {
  threads: ChatThread[];
  activeThreadId: string | null;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onSelectThread: (threadId: string) => void;
  onCreateThread: () => Promise<void>;
  onRenameThread: (threadId: string, title: string) => Promise<void>;
  onDeleteThread: (threadId: string) => Promise<void>;
}

function formatRelativeDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfDate = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const dayDiff = Math.round((startOfToday - startOfDate) / 86_400_000);
  if (dayDiff === 0) {
    return "Today";
  }
  if (dayDiff === 1) {
    return "Yesterday";
  }
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function TalksSidebar({
  threads,
  activeThreadId,
  collapsed,
  onToggleCollapse,
  onSelectThread,
  onCreateThread,
  onRenameThread,
  onDeleteThread,
}: TalksSidebarProps) {
  const [search, setSearch] = useState("");
  const [creating, setCreating] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const normalizedSearch = search.trim().toLowerCase();

  const { pinnedThreads, recentThreads } = useMemo(() => {
    const pinned: ChatThread[] = [];
    const recent: ChatThread[] = [];
    for (const thread of threads) {
      if (normalizedSearch && !thread.title.toLowerCase().includes(normalizedSearch)) {
        continue;
      }
      if (thread.is_default_quick_chat) {
        pinned.push(thread);
      } else {
        recent.push(thread);
      }
    }
    return { pinnedThreads: pinned, recentThreads: recent };
  }, [threads, normalizedSearch]);

  if (collapsed) {
    return null;
  }

  async function handleCreate() {
    if (creating) {
      return;
    }
    setCreating(true);
    setError(null);
    try {
      await onCreateThread();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not create talk.");
    } finally {
      setCreating(false);
    }
  }

  function startRename(thread: ChatThread) {
    setRenamingId(thread.id);
    setRenameValue(thread.title);
    setError(null);
  }

  async function submitRename(event: FormEvent, threadId: string) {
    event.preventDefault();
    const trimmed = renameValue.trim();
    if (!trimmed) {
      setRenamingId(null);
      return;
    }
    setBusyId(threadId);
    setError(null);
    try {
      await onRenameThread(threadId, trimmed);
      setRenamingId(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not rename talk.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(threadId: string) {
    setBusyId(threadId);
    setError(null);
    try {
      await onDeleteThread(threadId);
      if (renamingId === threadId) {
        setRenamingId(null);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not delete talk.");
    } finally {
      setBusyId(null);
    }
  }

  function renderThreadRow(thread: ChatThread) {
    const isActive = thread.id === activeThreadId;
    const isBusy = busyId === thread.id;
    const isPinned = thread.is_default_quick_chat;

    if (renamingId === thread.id) {
      return (
        <form
          key={thread.id}
          onSubmit={(e) => void submitRename(e, thread.id)}
          className="flex items-center gap-1 px-1.5 py-1 rounded-[4px] bg-elevated border border-border-focus"
        >
          <input
            type="text"
            value={renameValue}
            onChange={(e) => setRenameValue(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                setRenamingId(null);
              }
            }}
            maxLength={80}
            autoFocus
            disabled={isBusy}
            aria-label="Rename talk"
            className="flex-1 min-w-0 h-6 px-1.5 rounded-[2px] bg-inset text-[12px] text-ink-primary focus:outline-none"
          />
          <button
            type="submit"
            disabled={isBusy}
            aria-label="Save talk title"
            className="w-6 h-6 rounded-[4px] text-positive hover:bg-hover flex items-center justify-center shrink-0 cursor-pointer disabled:opacity-45"
          >
            <Check className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            disabled={isBusy}
            onClick={() => setRenamingId(null)}
            aria-label="Cancel rename"
            className="w-6 h-6 rounded-[4px] text-ink-muted hover:text-ink-primary hover:bg-hover flex items-center justify-center shrink-0 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </form>
      );
    }

    return (
      <div
        key={thread.id}
        className={`group relative rounded-[4px] border transition-colors ${
          isActive
            ? "bg-elevated border-accent"
            : "border-transparent hover:bg-hover"
        }`}
      >
        <button
          type="button"
          onClick={() => onSelectThread(thread.id)}
          className="w-full text-left px-2.5 py-2 flex flex-col gap-0.5 cursor-pointer min-w-0"
        >
          <div className="flex items-center justify-between gap-1.5 min-w-0">
            <span
              className={`text-[12px] font-medium truncate ${
                isActive ? "text-ink-primary" : "text-ink-secondary group-hover:text-ink-primary"
              } ${!isPinned ? "group-hover:pr-11 group-focus-within:pr-11" : ""}`}
            >
              {thread.title}
            </span>
            {isPinned && (
              <span className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-[10px] font-medium text-ink-secondary shrink-0">
                Dashboard
              </span>
            )}
          </div>
          {!isPinned && (
            <span className="text-[10px] text-ink-muted tabular-nums">
              {formatRelativeDate(thread.updated_at)}
            </span>
          )}
        </button>

        {!isPinned && (
          <div className="absolute right-1.5 top-1.5 flex items-center gap-0.5 opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity">
            <button
              type="button"
              disabled={isBusy}
              onClick={() => startRename(thread)}
              aria-label={`Rename ${thread.title}`}
              title="Rename talk"
              className="w-6 h-6 rounded-[4px] bg-elevated/90 text-ink-muted hover:text-ink-primary hover:bg-hover flex items-center justify-center cursor-pointer disabled:opacity-45"
            >
              <Pencil className="w-3 h-3" />
            </button>
            <button
              type="button"
              disabled={isBusy}
              onClick={() => void handleDelete(thread.id)}
              aria-label={`Delete ${thread.title}`}
              title="Delete talk"
              className="w-6 h-6 rounded-[4px] bg-elevated/90 text-ink-muted hover:text-danger hover:bg-hover flex items-center justify-center cursor-pointer disabled:opacity-45"
            >
              <Trash2 className="w-3 h-3" />
            </button>
          </div>
        )}
      </div>
    );
  }

  const hasResults = pinnedThreads.length > 0 || recentThreads.length > 0;

  return (
    <aside
      aria-label="Talks"
      className="w-[248px] shrink-0 bg-surface border-r border-border-default flex flex-col h-full select-none"
    >
      <div className="p-3 space-y-2 shrink-0">
        <button
          type="button"
          disabled={creating}
          onClick={() => void handleCreate()}
          className="w-full h-8 rounded-[4px] bg-accent text-ink-on-accent font-semibold text-[12px] hover:bg-accent-hover active:scale-[0.98] flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>New Talk</span>
        </button>

        <div className="relative">
          <Search
            className="w-3.5 h-3.5 text-ink-muted pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2"
            aria-hidden="true"
          />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search talks..."
            aria-label="Search talks"
            className="w-full h-[30px] pl-8 pr-7 bg-inset border border-border-default rounded-[4px] text-[12px] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none"
          />
          {search.length > 0 && (
            <button
              type="button"
              onClick={() => setSearch("")}
              aria-label="Clear search"
              className="w-5 h-5 rounded-[2px] text-ink-muted hover:text-ink-primary absolute right-1.5 top-1/2 -translate-y-1/2 flex items-center justify-center cursor-pointer"
            >
              <X className="w-3 h-3" />
            </button>
          )}
        </div>

        {error && (
          <p className="text-[11px] text-danger px-0.5" role="alert">
            {error}
          </p>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-3 pb-3 space-y-4">
        {!hasResults ? (
          <p className="text-[12px] text-ink-muted px-1 py-4 text-center">
            {normalizedSearch ? "No matching talks." : "No talks yet."}
          </p>
        ) : (
          <>
            {pinnedThreads.length > 0 && (
              <div>
                <h2 className="text-[10px] font-semibold uppercase tracking-[0.06em] text-ink-muted px-1 mb-1.5">
                  Pinned
                </h2>
                <div className="space-y-1">{pinnedThreads.map(renderThreadRow)}</div>
              </div>
            )}

            {recentThreads.length > 0 && (
              <div>
                <h2 className="text-[10px] font-semibold uppercase tracking-[0.06em] text-ink-muted px-1 mb-1.5">
                  Recent
                </h2>
                <div className="space-y-1">{recentThreads.map(renderThreadRow)}</div>
              </div>
            )}
          </>
        )}
      </div>

      <div className="border-t border-border-subtle p-3 shrink-0">
        <button
          type="button"
          onClick={onToggleCollapse}
          className="w-full h-7 px-2 rounded-[4px] text-[12px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center gap-2 transition-colors cursor-pointer"
        >
          <PanelLeftClose className="w-3.5 h-3.5 shrink-0" />
          <span>Hide sidebar</span>
        </button>
      </div>
    </aside>
  );
}
