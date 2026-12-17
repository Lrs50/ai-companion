import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ChevronDown,
  ChevronUp,
  Maximize2,
  PanelRightOpen,
  Pin,
  Send,
  Square,
  SquarePen,
  X,
} from "lucide-react";
import type { ChatMessage } from "../../api";
import { ActionBannerList } from "../chat/ActionBannerList";
import { MarkdownMessage } from "../chat/MarkdownMessage";
import type { StreamingState } from "../chat/useCompanionChat";

interface SpeechBoxProps {
  open: boolean;
  anchorX: number;
  anchorY: number;
  spriteSize: number;
  companionName: string;
  displayName: string;
  messages: ChatMessage[];
  sending: boolean;
  onSend: (content: string) => Promise<void>;
  onClose: () => void;
  onDockToDrawer?: () => void;
  onNewConversation?: () => Promise<void>;
  streaming?: StreamingState;
  quickChatThreadId?: string | null;
  busyActionIds?: Record<string, boolean>;
  suggestFullChat?: boolean;
  onDismissSuggestFullChat?: () => void;
  onOpenFullChat?: () => void;
  onStopStreaming?: () => Promise<void>;
  onConfirmAction?: (actionId: string) => Promise<void>;
  onCancelAction?: (actionId: string) => Promise<void>;
  onUndoAction?: (actionId: string) => Promise<void>;
}

const QUICK_REPLIES = ["Check my board", "Plan today"];
const MAX_TEXTAREA_HEIGHT_PX = 96;

function ToolBadges({ badges, keyPrefix }: { badges: string[]; keyPrefix: string }) {
  if (badges.length === 0) {
    return null;
  }
  return (
    <div className="flex flex-wrap items-center gap-1">
      {badges.map((badge, idx) => (
        <span
          key={`${keyPrefix}-badge-${idx}`}
          className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-[10px] font-medium text-ink-muted"
        >
          {badge}
        </span>
      ))}
    </div>
  );
}

export function SpeechBox({
  open,
  anchorX,
  anchorY,
  spriteSize,
  companionName,
  displayName,
  messages,
  sending,
  onSend,
  onClose,
  onDockToDrawer,
  onNewConversation,
  streaming,
  quickChatThreadId,
  busyActionIds,
  suggestFullChat = false,
  onDismissSuggestFullChat,
  onOpenFullChat,
  onStopStreaming,
  onConfirmAction,
  onCancelAction,
  onUndoAction,
}: SpeechBoxProps) {
  const [draft, setDraft] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [resetting, setResetting] = useState(false);
  const boxRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const threadEndRef = useRef<HTMLDivElement | null>(null);

  const isThreadMatch =
    !quickChatThreadId || !streaming?.threadId || streaming.threadId === quickChatThreadId;
  const activeStream =
    streaming?.active && (!quickChatThreadId || streaming.threadId === quickChatThreadId)
      ? streaming
      : null;
  const isStreaming = Boolean(activeStream) || sending;
  const streamError = streaming?.error && isThreadMatch ? streaming.error : null;
  const streamPartialText = activeStream?.partialText ?? "";
  const streamActivityLabel = activeStream?.activityLabel ?? null;
  const streamToolBadges = activeStream?.toolBadges ?? [];

  useEffect(() => {
    if (!open) {
      return;
    }
    function handleKeyDown(event: KeyboardEvent | globalThis.KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    function handlePointerDown(event: MouseEvent) {
      if (pinned) {
        return;
      }
      const target = event.target as HTMLElement | null;
      if (!target) {
        return;
      }
      if (boxRef.current?.contains(target)) {
        return;
      }
      if (target.closest("[data-companion-trigger='true']")) {
        return;
      }
      onClose();
    }
    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("mousedown", handlePointerDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("mousedown", handlePointerDown);
    };
  }, [open, pinned, onClose]);

  useEffect(() => {
    if (open && (expanded || isStreaming)) {
      threadEndRef.current?.scrollIntoView({
        behavior: isStreaming ? "auto" : "smooth",
        block: "end",
      });
    }
  }, [messages.length, open, expanded, isStreaming, streamPartialText, streamActivityLabel]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) {
      return;
    }
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT_PX)}px`;
  }, [draft]);

  if (!open) {
    return null;
  }

  const viewportW = typeof window !== "undefined" ? window.innerWidth : 1280;
  const viewportH = typeof window !== "undefined" ? window.innerHeight : 800;
  const boxWidth = Math.min(392, Math.max(300, viewportW - 24));
  const catCenterX = anchorX + spriteSize / 2;
  const placeBelow = anchorY < viewportH * 0.48;

  const left = Math.max(12, Math.min(catCenterX - boxWidth / 2, viewportW - boxWidth - 12));
  const tailLeft = Math.max(18, Math.min(catCenterX - left - 6, boxWidth - 28));
  const top = placeBelow ? anchorY + spriteSize + 8 : undefined;
  const bottom = placeBelow ? undefined : Math.max(12, viewportH - anchorY + 8);

  const latestAssistant = [...messages].reverse().find((m) => m.role === "assistant");

  async function sendDraft() {
    const trimmed = draft.trim();
    if (!trimmed || isStreaming) {
      return;
    }
    setDraft("");
    await onSend(trimmed);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    await sendDraft();
  }

  function handleTextareaKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void sendDraft();
    }
  }

  return (
    <div
      ref={boxRef}
      role="dialog"
      aria-label={`Chat with ${companionName}`}
      className="fixed rounded-[6px] bg-elevated border border-border-focus p-3 flex flex-col gap-2.5"
      style={{
        width: `${boxWidth}px`,
        left: `${left}px`,
        top: top !== undefined ? `${top}px` : undefined,
        bottom: bottom !== undefined ? `${bottom}px` : undefined,
        boxShadow: "var(--elevation-overlay)",
        zIndex: "var(--z-speech-box)",
      }}
    >
      <div
        aria-hidden="true"
        className="absolute w-3 h-3 bg-elevated border-border-focus rotate-45"
        style={
          placeBelow
            ? { top: "-7px", left: `${tailLeft}px`, borderTopWidth: "1px", borderLeftWidth: "1px" }
            : {
                bottom: "-7px",
                left: `${tailLeft}px`,
                borderBottomWidth: "1px",
                borderRightWidth: "1px",
              }
        }
      />

      <div className="flex items-center justify-between gap-2 border-b border-border-subtle pb-2">
        <div className="flex items-center gap-2 min-w-0">
          <img
            src="/assets/icons/cat_mini.png"
            alt=""
            width={24}
            height={24}
            className="pixelated shrink-0"
            style={{ width: "24px", height: "24px" }}
          />
          <span className="text-[13px] font-semibold text-ink-primary truncate">
            {companionName}
          </span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            className="h-6 px-1.5 rounded-[4px] text-[11px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center gap-1 cursor-pointer"
          >
            <span>{expanded ? "Compact" : `Thread (${messages.length})`}</span>
            {expanded ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
          </button>

          <button
            type="button"
            aria-pressed={pinned}
            onClick={() => setPinned((prev) => !prev)}
            title={pinned ? "Unpin bubble" : "Pin bubble open while using cards"}
            aria-label={pinned ? "Unpin bubble" : "Pin bubble"}
            className={`h-6 px-1.5 rounded-[4px] border text-[11px] flex items-center gap-1 transition-colors cursor-pointer ${
              pinned
                ? "border-accent text-accent"
                : "border-transparent text-ink-secondary hover:text-ink-primary hover:bg-hover"
            }`}
            style={pinned ? { backgroundColor: "var(--color-accent-muted)" } : undefined}
          >
            <Pin className="w-3 h-3" />
            <span>{pinned ? "Pinned" : "Pin"}</span>
          </button>

          {onDockToDrawer && (
            <button
              type="button"
              onClick={onDockToDrawer}
              title="Dock chat panel beside dashboard"
              aria-label="Dock chat panel"
              className="h-6 px-1.5 rounded-[4px] border border-border-default bg-surface text-[11px] font-medium text-ink-primary hover:bg-hover flex items-center gap-1 transition-colors cursor-pointer"
            >
              <PanelRightOpen className="w-3 h-3" />
              <span>Dock</span>
            </button>
          )}

          {onNewConversation && (
            <button
              type="button"
              disabled={resetting || isStreaming || messages.length === 0}
              onClick={() => {
                setResetting(true);
                void onNewConversation()
                  .then(() => {
                    setExpanded(false);
                    textareaRef.current?.focus();
                  })
                  .finally(() => setResetting(false));
              }}
              title="New conversation"
              aria-label="New conversation"
              className="w-6 h-6 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center justify-center transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <SquarePen className="w-3.5 h-3.5" />
            </button>
          )}

          {onOpenFullChat && (
            <button
              type="button"
              onClick={onOpenFullChat}
              title="Open full chat"
              aria-label="Open full chat"
              className="w-6 h-6 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center justify-center cursor-pointer"
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label="Close chat"
            className="w-6 h-6 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center justify-center cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {expanded ? (
        <div className="max-h-[300px] overflow-y-auto space-y-2 pr-1">
          {messages.length === 0 && !isStreaming ? (
            <p className="text-[12.5px] text-ink-secondary">
              Nothing here yet, {displayName}. Send a message below.
            </p>
          ) : (
            <>
              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`rounded-[4px] px-2.5 py-2 text-[12.5px] leading-[1.45] space-y-1.5 ${
                    msg.role === "user"
                      ? "bg-surface border border-border-default text-ink-primary ml-6"
                      : "bg-inset border border-border-subtle text-ink-primary mr-2"
                  }`}
                >
                  <span className="block text-[10px] uppercase tracking-[0.04em] text-ink-muted">
                    {msg.role === "user" ? displayName : companionName}
                  </span>
                  {msg.role === "assistant" ? (
                    <>
                      <ToolBadges badges={msg.tool_badges} keyPrefix={msg.id} />
                      <MarkdownMessage content={msg.content} compact />
                    </>
                  ) : (
                    <p className="whitespace-pre-wrap break-words m-0">{msg.content}</p>
                  )}
                  {msg.actions.length > 0 &&
                    onConfirmAction &&
                    onCancelAction &&
                    onUndoAction && (
                      <ActionBannerList
                        compact
                        actions={msg.actions}
                        busyActionIds={busyActionIds}
                        onConfirm={onConfirmAction}
                        onCancel={onCancelAction}
                        onUndo={onUndoAction}
                      />
                    )}
                </div>
              ))}
              {isStreaming && (
                <div className="rounded-[4px] px-2.5 py-2 text-[12.5px] leading-[1.45] space-y-1.5 bg-inset border border-border-subtle text-ink-primary mr-2">
                  <span className="block text-[10px] uppercase tracking-[0.04em] text-ink-muted">
                    {companionName}
                  </span>
                  <ToolBadges badges={streamToolBadges} keyPrefix="stream-expanded" />
                  {streamActivityLabel && (
                    <p className="text-[11px] text-ink-muted animate-pulse">
                      {streamActivityLabel}
                    </p>
                  )}
                  {streamPartialText ? (
                    <MarkdownMessage content={streamPartialText} compact />
                  ) : (
                    !streamActivityLabel && (
                      <p className="text-[11px] text-ink-muted animate-pulse">Thinking...</p>
                    )
                  )}
                </div>
              )}
            </>
          )}
          <div ref={threadEndRef} />
        </div>
      ) : (
        <div className="max-h-[280px] overflow-y-auto space-y-2 pr-1">
          {isStreaming ? (
            <>
              <ToolBadges badges={streamToolBadges} keyPrefix="stream-compact" />
              {streamActivityLabel && (
                <p className="text-[12px] text-ink-muted animate-pulse">{streamActivityLabel}</p>
              )}
              {streamPartialText ? (
                <MarkdownMessage content={streamPartialText} compact />
              ) : (
                !streamActivityLabel && (
                  <p className="text-[12px] text-ink-muted animate-pulse">Thinking...</p>
                )
              )}
            </>
          ) : (
            <>
              {latestAssistant && (
                <ToolBadges badges={latestAssistant.tool_badges} keyPrefix={latestAssistant.id} />
              )}
              <MarkdownMessage
                content={latestAssistant?.content ?? `Hey ${displayName}.`}
                compact
              />
              {latestAssistant &&
                latestAssistant.actions.length > 0 &&
                onConfirmAction &&
                onCancelAction &&
                onUndoAction && (
                  <ActionBannerList
                    compact
                    actions={latestAssistant.actions}
                    busyActionIds={busyActionIds}
                    onConfirm={onConfirmAction}
                    onCancel={onCancelAction}
                    onUndo={onUndoAction}
                  />
                )}
            </>
          )}
          <div ref={threadEndRef} />
        </div>
      )}

      {streamError && (
        <div
          role="alert"
          className="rounded-[4px] border border-danger/50 px-2 py-1.5 text-[11px] leading-[1.35] text-danger flex items-center gap-1.5"
          style={{ backgroundColor: "var(--color-status-danger-muted)" }}
        >
          <AlertCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 break-words">{streamError}</span>
        </div>
      )}

      {suggestFullChat && (onDockToDrawer || onOpenFullChat) && (
        <div
          className="rounded-[4px] border px-2.5 py-2 space-y-1.5"
          style={{
            backgroundColor: "var(--color-accent-muted)",
            borderColor: "var(--color-accent-primary)",
          }}
        >
          <p className="text-[12px] leading-[1.35] text-ink-primary">
            This bubble is getting cramped. Dock beside your board or switch to full chat?
          </p>
          <div className="flex flex-wrap items-center gap-1.5">
            {onDockToDrawer && (
              <button
                type="button"
                onClick={onDockToDrawer}
                className="px-2 py-0.5 rounded-[4px] bg-accent text-ink-on-accent text-[11px] font-semibold hover:bg-accent-hover active:scale-[0.98] transition-colors cursor-pointer"
              >
                Dock to side
              </button>
            )}
            {onOpenFullChat && (
              <button
                type="button"
                onClick={onOpenFullChat}
                className="px-2 py-0.5 rounded-[4px] bg-surface border border-border-strong text-[11px] font-medium text-ink-primary hover:bg-hover active:scale-[0.98] transition-colors cursor-pointer"
              >
                Open Chat
              </button>
            )}
            <button
              type="button"
              onClick={() => onDismissSuggestFullChat?.()}
              className="px-2 py-0.5 rounded-[4px] bg-surface border border-border-default text-[11px] text-ink-secondary hover:text-ink-primary active:scale-[0.98] transition-colors cursor-pointer"
            >
              Stay
            </button>
          </div>
        </div>
      )}

      {messages.length <= 2 && !suggestFullChat && (
        <div className="flex flex-wrap gap-1.5">
          {QUICK_REPLIES.map((chip) => (
            <button
              key={chip}
              type="button"
              disabled={isStreaming}
              onClick={() => void onSend(chip)}
              className="px-2 py-0.5 rounded-[4px] bg-surface border border-border-strong text-[12px] text-ink-secondary hover:border-border-focus hover:text-ink-primary active:scale-[0.98] disabled:opacity-45 disabled:cursor-not-allowed transition-colors cursor-pointer"
            >
              {chip}
            </button>
          ))}
        </div>
      )}

      <form onSubmit={(e) => void handleSubmit(e)} className="flex items-end gap-1.5">
        <textarea
          ref={textareaRef}
          rows={1}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleTextareaKeyDown}
          placeholder="Say something... (Shift+Enter for new line)"
          aria-label="Message companion"
          disabled={isStreaming}
          className="flex-1 resize-none min-h-[30px] px-2.5 py-1.5 rounded-[4px] bg-inset border border-border-strong text-[12px] leading-[1.4] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none disabled:opacity-60"
          style={{ maxHeight: `${MAX_TEXTAREA_HEIGHT_PX}px` }}
        />
        {isStreaming && onStopStreaming ? (
          <button
            type="button"
            onClick={() => void onStopStreaming()}
            aria-label="Stop response"
            title="Stop response"
            className="h-[30px] w-[30px] rounded-[4px] bg-surface border border-border-strong text-ink-primary hover:border-danger hover:text-danger active:scale-[0.98] flex items-center justify-center cursor-pointer shrink-0 transition-colors"
          >
            <Square className="w-3 h-3 fill-current" />
          </button>
        ) : (
          <button
            type="submit"
            disabled={isStreaming || !draft.trim()}
            aria-label="Send message"
            className="h-[30px] w-[30px] rounded-[4px] bg-accent text-ink-on-accent hover:bg-accent-hover active:scale-[0.98] disabled:opacity-45 flex items-center justify-center cursor-pointer shrink-0"
          >
            <Send className="w-3.5 h-3.5" />
          </button>
        )}
      </form>
    </div>
  );
}
