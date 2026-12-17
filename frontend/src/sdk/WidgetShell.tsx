import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { GripVertical, Pencil, X } from "lucide-react";
import { PixelIcon } from "./PixelIcon";

export type WidgetStatus = "ready" | "loading" | "empty" | "stale" | "error";

interface WidgetShellProps {
  title: string;
  iconSrc: string;
  status?: WidgetStatus;
  metaText?: string;
  errorMessage?: string;
  emptyMessage?: string;
  onRetry?: () => void;
  customizeMode?: boolean;
  onRename?: (nextTitle: string) => void;
  onRemove?: () => void;
  headerActions?: ReactNode;
  children?: ReactNode;
}

export function WidgetShell({
  title,
  iconSrc,
  status = "ready",
  metaText,
  errorMessage,
  emptyMessage,
  onRetry,
  customizeMode = false,
  onRename,
  onRemove,
  headerActions,
  children,
}: WidgetShellProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(title);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const committedRef = useRef(false);

  useEffect(() => {
    if (!editing) {
      setDraft(title);
    }
  }, [title, editing]);

  useEffect(() => {
    if (editing) {
      committedRef.current = false;
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  function startEditing() {
    if (!onRename) {
      return;
    }
    committedRef.current = false;
    setDraft(title);
    setEditing(true);
  }

  function commitRename() {
    if (committedRef.current) {
      return;
    }
    committedRef.current = true;
    const trimmed = draft.trim();
    setEditing(false);
    if (trimmed && trimmed !== title && onRename) {
      onRename(trimmed);
    } else {
      setDraft(title);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") {
      event.preventDefault();
      commitRename();
    } else if (event.key === "Escape") {
      event.preventDefault();
      committedRef.current = true;
      setDraft(title);
      setEditing(false);
    }
  }

  return (
    <section
      className={`h-full w-full flex flex-col rounded-[6px] bg-surface border overflow-hidden transition-colors duration-[120ms] ${
        customizeMode ? "border-border-strong" : "border-border-default"
      }`}
    >
      <header
        className="group/header flex items-center justify-between gap-2 px-3 border-b border-border-subtle shrink-0"
        style={{ height: "var(--space-widget-header-height)" }}
      >
        <div className="flex items-center gap-2 min-w-0 flex-1">
          {customizeMode && (
            <span
              className="widget-drag-handle cursor-grab active:cursor-grabbing text-ink-muted hover:text-ink-primary flex items-center shrink-0"
              title="Drag to move card"
              aria-label="Drag to move card"
            >
              <GripVertical className="w-3.5 h-3.5" />
            </span>
          )}
          <PixelIcon src={iconSrc} size={24} />
          {editing ? (
            <input
              ref={inputRef}
              type="text"
              value={draft}
              maxLength={80}
              onChange={(e) => setDraft(e.target.value)}
              onBlur={commitRename}
              onKeyDown={handleKeyDown}
              onMouseDown={(e) => e.stopPropagation()}
              aria-label="Rename widget"
              className="flex-1 min-w-0 h-6 px-1.5 rounded-[4px] bg-inset border border-border-focus text-[13px] font-semibold tracking-[-0.01em] text-ink-primary focus:outline-none"
            />
          ) : (
            <div className="flex items-center gap-1 min-w-0">
              <h2
                onDoubleClick={startEditing}
                title={onRename ? `${title} (double-click to rename)` : title}
                className={`text-[14px] font-semibold tracking-[-0.01em] text-ink-primary truncate ${
                  onRename ? "cursor-text" : ""
                }`}
              >
                {title}
              </h2>
              {onRename && (
                <button
                  type="button"
                  onClick={startEditing}
                  aria-label={`Rename ${title}`}
                  title="Rename widget"
                  className={`w-5 h-5 rounded-[4px] flex items-center justify-center text-ink-muted hover:text-ink-primary hover:bg-hover transition-opacity shrink-0 cursor-pointer ${
                    customizeMode
                      ? "opacity-100"
                      : "opacity-0 group-hover/header:opacity-100 focus:opacity-100"
                  }`}
                >
                  <Pencil className="w-3 h-3" />
                </button>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {metaText && (
            <span className="text-[11px] font-medium tracking-[0.02em] text-ink-muted tabular-nums">
              {metaText}
            </span>
          )}
          {headerActions}
          {customizeMode && onRemove && (
            <button
              type="button"
              onClick={onRemove}
              aria-label={`Remove ${title}`}
              title={`Remove ${title}`}
              className="w-6 h-6 rounded-[4px] flex items-center justify-center text-ink-muted hover:text-danger hover:bg-hover active:scale-[0.98] transition-colors cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </header>

      <div className="flex-1 min-h-0 p-3 flex flex-col overflow-hidden">
        {status === "loading" && (
          <div className="space-y-2 animate-pulse" aria-busy="true">
            <div className="h-3.5 w-2/3 rounded-[2px] bg-elevated" />
            <div className="h-3.5 w-full rounded-[2px] bg-hover" />
            <div className="h-3.5 w-4/5 rounded-[2px] bg-elevated" />
          </div>
        )}

        {status === "error" && (
          <div
            className="rounded-[4px] border border-danger p-2.5 text-[12px] text-danger flex items-center justify-between gap-2"
            style={{ backgroundColor: "var(--color-status-danger-muted)" }}
            role="alert"
          >
            <span>{errorMessage ?? "Unable to load widget data."}</span>
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="px-2 py-1 rounded-[4px] bg-surface border border-border-strong text-ink-primary hover:bg-hover active:scale-[0.98] text-[12px] cursor-pointer shrink-0"
              >
                Retry
              </button>
            )}
          </div>
        )}

        {status === "empty" && (
          <div className="flex-1 flex items-center justify-center text-[12px] text-ink-muted text-center">
            {emptyMessage ?? "Nothing here yet."}
          </div>
        )}

        {(status === "ready" || status === "stale") && (
          <>
            {status === "stale" && errorMessage && (
              <div
                className="mb-1.5 rounded-[4px] border border-danger/30 px-2 py-0.5 text-[11px] text-danger leading-[1.35] shrink-0 truncate"
                style={{ backgroundColor: "var(--color-status-danger-muted)" }}
                title={errorMessage}
                role="alert"
              >
                {errorMessage}
              </div>
            )}
            {children}
          </>
        )}
      </div>
    </section>
  );
}
