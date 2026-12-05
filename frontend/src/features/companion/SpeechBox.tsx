import { type FormEvent, useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Send, X } from "lucide-react";
import type { ChatMessage } from "../../api/client";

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
}

const QUICK_REPLIES = ["Hey", "Sky", "Memory"];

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
}: SpeechBoxProps) {
  const [draft, setDraft] = useState("");
  const [expanded, setExpanded] = useState(false);
  const boxRef = useRef<HTMLDivElement | null>(null);
  const threadEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    function handlePointerDown(event: MouseEvent) {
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
  }, [open, onClose]);

  useEffect(() => {
    if (open && expanded) {
      threadEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages.length, open, expanded]);

  if (!open) {
    return null;
  }

  const boxWidth = 320;
  const viewportW = typeof window !== "undefined" ? window.innerWidth : 1280;
  const viewportH = typeof window !== "undefined" ? window.innerHeight : 800;
  const catCenterX = anchorX + spriteSize / 2;
  const placeBelow = anchorY < viewportH * 0.48;

  const left = Math.max(12, Math.min(catCenterX - boxWidth / 2, viewportW - boxWidth - 12));
  const tailLeft = Math.max(18, Math.min(catCenterX - left - 6, boxWidth - 28));
  const top = placeBelow ? anchorY + spriteSize + 8 : undefined;
  const bottom = placeBelow ? undefined : Math.max(12, viewportH - anchorY + 8);

  const latestAssistant = [...messages].reverse().find((m) => m.role === "assistant");

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed || sending) {
      return;
    }
    setDraft("");
    await onSend(trimmed);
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
        <div className="flex items-center gap-2">
          <img
            src="/assets/icons/cat_mini.png"
            alt=""
            width={24}
            height={24}
            className="pixelated shrink-0"
            style={{ width: "24px", height: "24px" }}
          />
          <span className="text-[13px] font-semibold text-ink-primary">{companionName}</span>
        </div>
        <div className="flex items-center gap-1">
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
            onClick={onClose}
            aria-label="Close chat"
            className="w-6 h-6 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center justify-center cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {expanded ? (
        <div className="max-h-[210px] overflow-y-auto space-y-2 pr-1">
          {messages.length === 0 ? (
            <p className="text-[13px] text-ink-secondary">
              Nothing here yet, {displayName}. Send a message below.
            </p>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`rounded-[4px] px-2.5 py-1.5 text-[12px] leading-[1.4] ${
                  msg.role === "user"
                    ? "bg-surface border border-border-default text-ink-primary ml-5"
                    : "bg-inset border border-border-subtle text-ink-primary mr-3"
                }`}
              >
                <span className="block text-[10px] uppercase tracking-[0.04em] text-ink-muted mb-0.5">
                  {msg.role === "user" ? displayName : companionName}
                </span>
                {msg.content}
              </div>
            ))
          )}
          <div ref={threadEndRef} />
        </div>
      ) : (
        <p className="text-[13px] leading-[1.45] text-ink-primary">
          {sending ? "Thinking..." : (latestAssistant?.content ?? `Hey ${displayName}.`)}
        </p>
      )}

      <div className="flex flex-wrap gap-1.5">
        {QUICK_REPLIES.map((chip) => (
          <button
            key={chip}
            type="button"
            disabled={sending}
            onClick={() => void onSend(chip)}
            className="px-2 py-0.5 rounded-[4px] bg-surface border border-border-strong text-[12px] text-ink-secondary hover:border-border-focus hover:text-ink-primary active:scale-[0.98] disabled:opacity-45 transition-colors cursor-pointer"
          >
            {chip}
          </button>
        ))}
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="flex items-center gap-1.5">
        <input
          type="text"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Say something..."
          aria-label="Message companion"
          disabled={sending}
          className="flex-1 h-[30px] px-2.5 rounded-[4px] bg-inset border border-border-strong text-[12px] text-ink-primary placeholder:text-ink-muted focus:border-border-focus focus:outline-none"
        />
        <button
          type="submit"
          disabled={sending || !draft.trim()}
          aria-label="Send message"
          className="h-[30px] w-[30px] rounded-[4px] bg-accent text-ink-on-accent hover:bg-accent-hover active:scale-[0.98] disabled:opacity-45 flex items-center justify-center cursor-pointer shrink-0"
        >
          <Send className="w-3.5 h-3.5" />
        </button>
      </form>
    </div>
  );
}
