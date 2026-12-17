import {
  type ChangeEvent,
  type ClipboardEvent,
  type KeyboardEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  AlertCircle,
  Globe,
  Image as ImageIcon,
  ImagePlus,
  Maximize2,
  PanelRightClose,
  Send,
  Sparkles,
  Square,
  SquarePen,
  X,
} from "lucide-react";
import type { ChatMessage, ImageAttachment, SendChatOptions } from "../../api";
import type { CompanionManifest } from "../companion/types";
import { ActionBannerList } from "./ActionBannerList";
import { ImageAttachmentBar } from "./ImageAttachmentBar";
import {
  ACCEPTED_IMAGE_TYPES,
  MAX_IMAGE_ATTACHMENTS,
  readImageFileToAttachment,
} from "./imageAttachments";
import { MarkdownMessage } from "./MarkdownMessage";
import type { StreamingState } from "./useCompanionChat";

export interface DashboardChatDrawerProps {
  manifest: CompanionManifest | null;
  displayName: string;
  messages: ChatMessage[];
  quickChatThreadId: string | null;
  streaming: StreamingState;
  busyActionIds: Record<string, boolean>;
  onSend: (content: string, options: SendChatOptions) => Promise<void>;
  onStopStreaming: () => Promise<void>;
  onConfirmAction: (actionId: string) => Promise<void>;
  onCancelAction: (actionId: string) => Promise<void>;
  onUndoAction: (actionId: string) => Promise<void>;
  onSwitchToBubble: () => void;
  onOpenFullChat: () => void;
  onNewConversation?: () => Promise<void>;
  onClose: () => void;
}

const MAX_TEXTAREA_HEIGHT_PX = 128;

export function DashboardChatDrawer({
  manifest,
  displayName,
  messages,
  quickChatThreadId,
  streaming,
  busyActionIds,
  onSend,
  onStopStreaming,
  onConfirmAction,
  onCancelAction,
  onUndoAction,
  onSwitchToBubble,
  onOpenFullChat,
  onNewConversation,
  onClose,
}: DashboardChatDrawerProps) {
  const [draft, setDraft] = useState("");
  const [attachedImages, setAttachedImages] = useState<ImageAttachment[]>([]);
  const [imageError, setImageError] = useState<string | null>(null);
  const [webSearch, setWebSearch] = useState(true);
  const [thinkDeeper, setThinkDeeper] = useState(false);
  const [resetting, setResetting] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const companionName = manifest?.name ?? "Companion";
  const portraitSrc =
    manifest && manifest.portraits.idle
      ? `/api/companions/${encodeURIComponent(manifest.id)}/assets/${manifest.portraits.idle}`
      : "/assets/icons/cat_mini.png";

  const isThreadMatch =
    !quickChatThreadId || !streaming.threadId || streaming.threadId === quickChatThreadId;
  const showStreaming = streaming.active && isThreadMatch;
  const streamError = streaming.error && isThreadMatch ? streaming.error : null;

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({
      behavior: showStreaming ? "auto" : "smooth",
      block: "end",
    });
  }, [
    messages.length,
    showStreaming,
    streaming.partialText,
    streaming.activityLabel,
  ]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) {
      return;
    }
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT_PX)}px`;
  }, [draft]);

  async function addImageFiles(files: File[]) {
    if (files.length === 0) {
      return;
    }
    setImageError(null);
    const remainingSlots = MAX_IMAGE_ATTACHMENTS - attachedImages.length;
    if (remainingSlots <= 0) {
      setImageError(`You can attach up to ${MAX_IMAGE_ATTACHMENTS} images.`);
      return;
    }
    const filesToRead = files.slice(0, remainingSlots);
    const hitLimit = files.length > remainingSlots;
    const added: ImageAttachment[] = [];
    let failedCount = 0;

    for (const file of filesToRead) {
      try {
        const attachment = await readImageFileToAttachment(file);
        if (attachment) {
          added.push(attachment);
        } else {
          failedCount += 1;
        }
      } catch {
        failedCount += 1;
      }
    }

    if (added.length > 0) {
      setAttachedImages((prev) => [...prev, ...added].slice(0, MAX_IMAGE_ATTACHMENTS));
    }
    if (failedCount > 0) {
      setImageError("Could not attach image. Use a PNG, JPEG, WebP, or GIF under 4 MB.");
    } else if (hitLimit) {
      setImageError(`You can attach up to ${MAX_IMAGE_ATTACHMENTS} images.`);
    }
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const selected = event.target.files ? Array.from(event.target.files) : [];
    event.target.value = "";
    void addImageFiles(selected);
  }

  function handlePaste(event: ClipboardEvent<HTMLTextAreaElement>) {
    const items = event.clipboardData?.items;
    if (!items) {
      return;
    }
    const imageFiles: File[] = [];
    for (const item of Array.from(items)) {
      if (item.kind === "file" && item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) {
          imageFiles.push(file);
        }
      }
    }
    if (imageFiles.length === 0) {
      return;
    }
    if (!event.clipboardData.getData("text/plain")) {
      event.preventDefault();
    }
    void addImageFiles(imageFiles);
  }

  const canSend = !streaming.active && (draft.trim().length > 0 || attachedImages.length > 0);

  async function handleSend() {
    if (!canSend) {
      return;
    }
    const trimmed = draft.trim();
    const imagesToSend = attachedImages;
    setDraft("");
    setAttachedImages([]);
    setImageError(null);
    await onSend(trimmed, {
      images: imagesToSend,
      web_search: webSearch,
      surface: "chat_page",
      think_deeper: thinkDeeper,
    });
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void handleSend();
    }
  }

  return (
    <aside
      aria-label={`Docked chat with ${companionName}`}
      className="w-[400px] max-w-[92vw] shrink-0 bg-surface border-l border-border-default flex flex-col min-h-0"
      style={{ zIndex: "var(--z-drawer)" }}
    >
      <div className="h-[40px] px-3 border-b border-border-subtle flex items-center justify-between gap-2 shrink-0 select-none">
        <div className="flex items-center gap-2 min-w-0">
          <img
            src={portraitSrc}
            alt=""
            width={24}
            height={24}
            className="w-6 h-6 pixelated object-contain shrink-0"
          />
          <span className="text-[13px] font-semibold text-ink-primary truncate">
            {companionName}
          </span>
          <span className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-[10px] font-medium text-ink-muted shrink-0">
            Quick Chat
          </span>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={onSwitchToBubble}
            title="Switch back to floating bubble"
            aria-label="Switch to floating bubble"
            className="h-6 px-2 rounded-[4px] bg-elevated border border-border-default text-[11px] font-medium text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center gap-1 transition-colors cursor-pointer"
          >
            <PanelRightClose className="w-3 h-3" />
            <span>Bubble</span>
          </button>
          {onNewConversation && (
            <button
              type="button"
              disabled={resetting || showStreaming || messages.length === 0}
              onClick={() => {
                setResetting(true);
                void onNewConversation()
                  .then(() => {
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
          <button
            type="button"
            onClick={onOpenFullChat}
            title="Open full chat tab"
            aria-label="Open full chat"
            className="w-6 h-6 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center justify-center transition-colors cursor-pointer"
          >
            <Maximize2 className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close chat panel"
            className="w-6 h-6 rounded-[4px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center justify-center transition-colors cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto px-3.5 py-3 space-y-3.5">
        {messages.length === 0 && !showStreaming ? (
          <div className="h-full flex flex-col items-center justify-center text-center py-8 px-4">
            <div className="w-12 h-12 rounded-[6px] bg-elevated border border-border-default flex items-center justify-center mb-2.5">
              <img
                src={portraitSrc}
                alt=""
                width={40}
                height={40}
                className="w-10 h-10 pixelated object-contain"
              />
            </div>
            <p className="text-[13px] font-semibold text-ink-primary">
              Talk alongside your board
            </p>
            <p className="text-[12px] text-ink-secondary mt-1 max-w-[260px]">
              Hey {displayName}. Edit your notes and tasks on the left while we figure things out
              here.
            </p>
          </div>
        ) : (
          <>
            {messages.map((msg) => {
              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-[86%] rounded-[6px] bg-elevated border border-border-default px-3 py-2 text-[12.5px] text-ink-primary">
                      {msg.attachments.length > 0 && (
                        <div className="flex flex-wrap gap-1 mb-1.5">
                          {msg.attachments.map((attachment, idx) => (
                            <span
                              key={`${msg.id}-att-${idx}`}
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[4px] bg-inset border border-border-subtle text-[10px] text-ink-secondary"
                            >
                              <ImageIcon className="w-3 h-3 text-ink-muted shrink-0" />
                              <span className="truncate max-w-[140px]">
                                {attachment.name || "Attached image"}
                              </span>
                            </span>
                          ))}
                        </div>
                      )}
                      {msg.content.trim().length > 0 && (
                        <p className="whitespace-pre-wrap break-words leading-[1.48] m-0">
                          {msg.content}
                        </p>
                      )}
                    </div>
                  </div>
                );
              }

              return (
                <div
                  key={msg.id}
                  className="rounded-[6px] bg-inset border border-border-subtle p-3 space-y-1.5"
                >
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] font-semibold text-ink-primary">
                      {companionName}
                    </span>
                    {msg.tool_badges.map((badge, idx) => (
                      <span
                        key={`${msg.id}-badge-${idx}`}
                        className="px-1.5 py-0.5 rounded-[2px] bg-surface border border-border-subtle text-[10px] font-medium text-ink-muted"
                      >
                        {badge}
                      </span>
                    ))}
                  </div>
                  <MarkdownMessage content={msg.content} compact />
                  {msg.actions.length > 0 && (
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
              );
            })}

            {showStreaming && (
              <div className="rounded-[6px] bg-inset border border-border-subtle p-3 space-y-1.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[11px] font-semibold text-ink-primary">
                    {companionName}
                  </span>
                  {streaming.toolBadges.map((badge, idx) => (
                    <span
                      key={`drawer-stream-badge-${idx}`}
                      className="px-1.5 py-0.5 rounded-[2px] bg-surface border border-border-subtle text-[10px] font-medium text-ink-muted"
                    >
                      {badge}
                    </span>
                  ))}
                </div>
                {streaming.activityLabel && (
                  <p className="text-[12px] text-ink-muted animate-pulse">
                    {streaming.activityLabel}
                  </p>
                )}
                {streaming.partialText.length > 0 ? (
                  <MarkdownMessage content={streaming.partialText} compact />
                ) : (
                  !streaming.activityLabel && (
                    <p className="text-[12px] text-ink-muted animate-pulse">
                      Thinking this through...
                    </p>
                  )
                )}
              </div>
            )}
          </>
        )}

        {streamError && (
          <div
            role="alert"
            className="rounded-[6px] border border-danger/50 px-2.5 py-2 text-[12px] text-danger flex items-center gap-2"
            style={{ backgroundColor: "var(--color-status-danger-muted)" }}
          >
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span className="min-w-0 break-words">{streamError}</span>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      <div className="p-3 border-t border-border-subtle shrink-0 space-y-2">
        {(attachedImages.length > 0 || imageError !== null) && (
          <ImageAttachmentBar
            images={attachedImages}
            onRemove={(idx) => {
              setAttachedImages((prev) => prev.filter((_, i) => i !== idx));
              setImageError(null);
            }}
            error={imageError ?? undefined}
          />
        )}

        <div className="rounded-[6px] bg-inset border border-border-strong focus-within:border-border-focus p-2 transition-colors">
          <textarea
            ref={textareaRef}
            rows={2}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
            placeholder={`Message ${companionName} alongside your cards...`}
            aria-label={`Message ${companionName}`}
            disabled={streaming.active}
            className="w-full resize-none bg-transparent text-[12.5px] leading-[1.45] text-ink-primary placeholder:text-ink-muted focus:outline-none disabled:opacity-60"
            style={{ maxHeight: `${MAX_TEXTAREA_HEIGHT_PX}px` }}
          />

          <div className="pt-1.5 mt-1.5 border-t border-border-subtle flex flex-wrap items-center justify-between gap-1.5">
            <div className="flex flex-wrap items-center gap-1">
              <input
                ref={fileInputRef}
                type="file"
                accept={ACCEPTED_IMAGE_TYPES}
                multiple
                onChange={handleFileChange}
                className="hidden"
              />
              <button
                type="button"
                disabled={streaming.active || attachedImages.length >= MAX_IMAGE_ATTACHMENTS}
                onClick={() => fileInputRef.current?.click()}
                title="Attach image"
                className="h-6 px-2 rounded-[4px] bg-surface border border-border-default text-[11px] text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center gap-1 cursor-pointer disabled:opacity-45"
              >
                <ImagePlus className="w-3 h-3" />
                <span>Image</span>
              </button>

              <button
                type="button"
                aria-pressed={webSearch}
                onClick={() => setWebSearch((prev) => !prev)}
                className={`h-6 px-2 rounded-[4px] border text-[11px] font-medium flex items-center gap-1 cursor-pointer ${
                  webSearch
                    ? "border-accent text-accent"
                    : "bg-surface border-border-default text-ink-secondary hover:text-ink-primary"
                }`}
                style={webSearch ? { backgroundColor: "var(--color-accent-muted)" } : undefined}
              >
                <Globe className="w-3 h-3" />
                <span>{webSearch ? "Web: On" : "Web: Off"}</span>
              </button>

              <button
                type="button"
                aria-pressed={thinkDeeper}
                onClick={() => setThinkDeeper((prev) => !prev)}
                title="Take extra time on harder questions"
                className={`h-6 px-2 rounded-[4px] border text-[11px] font-medium flex items-center gap-1 cursor-pointer ${
                  thinkDeeper
                    ? "border-accent text-accent"
                    : "bg-surface border-border-default text-ink-secondary hover:text-ink-primary"
                }`}
                style={thinkDeeper ? { backgroundColor: "var(--color-accent-muted)" } : undefined}
              >
                <Sparkles className="w-3 h-3" />
                <span>Deeper</span>
              </button>
            </div>

            {streaming.active ? (
              <button
                type="button"
                onClick={() => void onStopStreaming()}
                className="h-6 px-2.5 rounded-[4px] bg-elevated border border-border-strong text-[11px] font-medium text-ink-primary hover:border-danger hover:text-danger flex items-center gap-1 cursor-pointer"
              >
                <Square className="w-2.5 h-2.5 fill-current" />
                <span>Stop</span>
              </button>
            ) : (
              <button
                type="button"
                disabled={!canSend}
                onClick={() => void handleSend()}
                className="h-6 px-2.5 rounded-[4px] bg-accent text-ink-on-accent font-semibold text-[11.5px] hover:bg-accent-hover active:scale-[0.98] disabled:opacity-45 disabled:cursor-not-allowed flex items-center gap-1 cursor-pointer"
              >
                <Send className="w-3 h-3" />
                <span>Send</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </aside>
  );
}
