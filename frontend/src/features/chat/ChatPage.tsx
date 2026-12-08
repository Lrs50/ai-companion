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
  PanelLeftOpen,
  PanelRightOpen,
  Send,
  Sparkles,
  Square,
} from "lucide-react";
import type {
  ChatMessage,
  ChatThread,
  ImageAttachment,
  SendChatOptions,
} from "../../api";
import type { CompanionMood } from "../../api/preferences";
import type { CompanionManifest, CompanionStateName } from "../companion/types";
import { ActionBannerList } from "./ActionBannerList";
import { ChatStudioRail } from "./ChatStudioRail";
import { ImageAttachmentBar } from "./ImageAttachmentBar";
import {
  ACCEPTED_IMAGE_TYPES,
  MAX_IMAGE_ATTACHMENTS,
  readImageFileToAttachment,
} from "./imageAttachments";
import { MarkdownMessage } from "./MarkdownMessage";
import { TalksSidebar } from "./TalksSidebar";
import type { StreamingState } from "./useCompanionChat";

export interface ChatPageProps {
  manifest: CompanionManifest | null;
  displayName: string;
  minutesOfDay: number;
  lampOn: boolean;
  threads: ChatThread[];
  activeThreadId: string | null;
  messages: ChatMessage[];
  loadingMessages: boolean;
  streaming: StreamingState;
  liveMood: CompanionMood | null;
  busyActionIds: Record<string, boolean>;
  onSelectThread: (threadId: string) => void;
  onCreateThread: () => Promise<void>;
  onRenameThread: (threadId: string, title: string) => Promise<void>;
  onDeleteThread: (threadId: string) => Promise<void>;
  onSendMessage: (
    threadId: string,
    content: string,
    options: SendChatOptions,
  ) => Promise<void>;
  onStopStreaming: () => Promise<void>;
  onConfirmAction: (actionId: string) => Promise<void>;
  onCancelAction: (actionId: string) => Promise<void>;
  onUndoAction: (actionId: string) => Promise<void>;
}

const STARTER_PROMPTS = [
  "Check my dashboard",
  "Plan my evening",
  "Look up something",
];
const MAX_TEXTAREA_HEIGHT_PX = 160;

export function ChatPage({
  manifest,
  displayName,
  minutesOfDay,
  lampOn,
  threads,
  activeThreadId,
  messages,
  loadingMessages,
  streaming,
  liveMood,
  busyActionIds,
  onSelectThread,
  onCreateThread,
  onRenameThread,
  onDeleteThread,
  onSendMessage,
  onStopStreaming,
  onConfirmAction,
  onCancelAction,
  onUndoAction,
}: ChatPageProps) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [rightRailCollapsed, setRightRailCollapsed] = useState(false);
  const [lampOverride, setLampOverride] = useState<boolean | null>(null);
  const [draft, setDraft] = useState("");
  const [attachedImages, setAttachedImages] = useState<ImageAttachment[]>([]);
  const [imageError, setImageError] = useState<string | null>(null);
  const [webSearch, setWebSearch] = useState(true);
  const [thinkDeeper, setThinkDeeper] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const companionName = manifest?.name ?? "Nebi";
  const portraitSrc =
    manifest && manifest.portraits.idle
      ? `/api/companions/${encodeURIComponent(manifest.id)}/assets/${manifest.portraits.idle}`
      : "/assets/icons/cat_mini.png";

  const activeThread = threads.find((thread) => thread.id === activeThreadId) ?? null;
  const showStreamingBubble =
    streaming.active && activeThreadId !== null && streaming.threadId === activeThreadId;
  const isEmptyThread =
    !loadingMessages && messages.length === 0 && !showStreamingBubble;

  const companionState: CompanionStateName =
    streaming.active && streaming.partialText.length > 0
      ? "talking"
      : streaming.active
        ? "thinking"
        : (liveMood ?? "idle");

  const effectiveLampOn = lampOverride ?? lampOn;

  useEffect(() => {
    setLampOverride(null);
  }, [lampOn]);

  useEffect(() => {
    if (isEmptyThread) {
      return;
    }
    messagesEndRef.current?.scrollIntoView({
      behavior: streaming.active ? "auto" : "smooth",
      block: "end",
    });
  }, [
    isEmptyThread,
    messages.length,
    streaming.active,
    streaming.partialText,
    streaming.activityLabel,
    activeThreadId,
  ]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) {
      return;
    }
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT_PX)}px`;
  }, [draft, isEmptyThread]);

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

  function handleRemoveImage(index: number) {
    setAttachedImages((prev) => prev.filter((_, idx) => idx !== index));
    setImageError(null);
  }

  const canSend =
    activeThreadId !== null &&
    !streaming.active &&
    (draft.trim().length > 0 || attachedImages.length > 0);

  async function submitPrompt(content: string, images: ImageAttachment[]) {
    if (!activeThreadId || streaming.active) {
      return;
    }
    const trimmed = content.trim();
    if (!trimmed && images.length === 0) {
      return;
    }
    setDraft("");
    setAttachedImages([]);
    setImageError(null);
    await onSendMessage(activeThreadId, trimmed, {
      images,
      web_search: webSearch,
      surface: "chat_page",
      think_deeper: thinkDeeper,
    });
  }

  async function handleSend() {
    if (!canSend) {
      return;
    }
    await submitPrompt(draft, attachedImages);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void handleSend();
    }
  }

  function renderComposer() {
    return (
      <div className="space-y-2 w-full">
        {(attachedImages.length > 0 || imageError !== null) && (
          <ImageAttachmentBar
            images={attachedImages}
            onRemove={handleRemoveImage}
            error={imageError ?? undefined}
          />
        )}

        <div className="bg-inset border border-border-strong focus-within:border-border-focus rounded-[6px] p-2.5 transition-colors">
          <textarea
            ref={textareaRef}
            rows={isEmptyThread ? 2 : 1}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
            placeholder={`Message ${companionName}, or paste an image...`}
            aria-label={`Message ${companionName}`}
            disabled={streaming.active || activeThreadId === null}
            className="w-full resize-none bg-transparent text-[13px] leading-[1.45] text-ink-primary placeholder:text-ink-muted focus:outline-none disabled:opacity-60"
            style={{ maxHeight: `${MAX_TEXTAREA_HEIGHT_PX}px` }}
          />

          <div className="pt-2 mt-2 border-t border-border-subtle flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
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
                disabled={
                  streaming.active ||
                  activeThreadId === null ||
                  attachedImages.length >= MAX_IMAGE_ATTACHMENTS
                }
                onClick={() => fileInputRef.current?.click()}
                title="Attach image"
                className="h-7 px-2 rounded-[4px] bg-surface border border-border-default text-[12px] text-ink-secondary hover:text-ink-primary hover:bg-hover active:scale-[0.98] flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
              >
                <ImagePlus className="w-3.5 h-3.5" />
                <span>+ Image</span>
              </button>

              <button
                type="button"
                aria-pressed={webSearch}
                onClick={() => setWebSearch((prev) => !prev)}
                className={`h-7 px-2 rounded-[4px] border text-[12px] font-medium active:scale-[0.98] flex items-center gap-1.5 transition-colors cursor-pointer ${
                  webSearch
                    ? "border-accent text-accent"
                    : "bg-surface border-border-default text-ink-secondary hover:text-ink-primary hover:bg-hover"
                }`}
                style={
                  webSearch ? { backgroundColor: "var(--color-accent-muted)" } : undefined
                }
              >
                <Globe className="w-3.5 h-3.5" />
                <span>{webSearch ? "Web: On" : "Web: Off"}</span>
              </button>

              <button
                type="button"
                aria-pressed={thinkDeeper}
                onClick={() => setThinkDeeper((prev) => !prev)}
                title="Take extra time on harder questions"
                className={`h-7 px-2 rounded-[4px] border text-[12px] font-medium active:scale-[0.98] flex items-center gap-1.5 transition-colors cursor-pointer ${
                  thinkDeeper
                    ? "border-accent text-accent"
                    : "bg-surface border-border-default text-ink-secondary hover:text-ink-primary hover:bg-hover"
                }`}
                style={
                  thinkDeeper ? { backgroundColor: "var(--color-accent-muted)" } : undefined
                }
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>Think deeper</span>
              </button>
            </div>

            {streaming.active ? (
              <button
                type="button"
                onClick={() => void onStopStreaming()}
                className="h-7 px-3 rounded-[4px] bg-elevated border border-border-strong text-[12px] font-medium text-ink-primary hover:border-danger hover:text-danger active:scale-[0.98] flex items-center gap-1.5 transition-colors cursor-pointer"
              >
                <Square className="w-3 h-3 fill-current" />
                <span>Stop</span>
              </button>
            ) : (
              <button
                type="button"
                disabled={!canSend}
                onClick={() => void handleSend()}
                className="h-7 px-3 rounded-[4px] bg-accent text-ink-on-accent font-semibold text-[12px] hover:bg-accent-hover active:scale-[0.98] disabled:opacity-45 disabled:cursor-not-allowed flex items-center gap-1.5 transition-colors cursor-pointer"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Send</span>
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 flex min-h-0 overflow-hidden bg-canvas">
      <TalksSidebar
        threads={threads}
        activeThreadId={activeThreadId}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        onSelectThread={onSelectThread}
        onCreateThread={onCreateThread}
        onRenameThread={onRenameThread}
        onDeleteThread={onDeleteThread}
      />

      <section
        aria-label={`Chat with ${companionName}`}
        className="flex-1 flex flex-col min-w-0 min-h-0 relative dot-grid-canvas overflow-hidden"
      >
        <div className="h-[40px] px-4 bg-canvas/90 border-b border-border-subtle flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            {sidebarCollapsed && (
              <button
                type="button"
                onClick={() => setSidebarCollapsed(false)}
                className="h-6 px-2 rounded-[4px] bg-surface border border-border-default text-[11px] font-medium text-ink-secondary hover:text-ink-primary hover:bg-hover flex items-center gap-1.5 transition-colors cursor-pointer shrink-0"
              >
                <PanelLeftOpen className="w-3.5 h-3.5" />
                <span>Talks</span>
              </button>
            )}
            <h1 className="text-[13px] font-semibold text-ink-primary truncate">
              {activeThread?.title ?? `Chat with ${companionName}`}
            </h1>
          </div>

          {rightRailCollapsed && (
            <button
              type="button"
              onClick={() => setRightRailCollapsed(false)}
              className="hidden lg:flex h-6 px-2 rounded-[4px] bg-surface border border-border-default text-[11px] font-medium text-ink-secondary hover:text-ink-primary hover:bg-hover items-center gap-1.5 transition-colors cursor-pointer shrink-0"
            >
              <PanelRightOpen className="w-3.5 h-3.5" />
              <span>Window</span>
            </button>
          )}
        </div>

        {isEmptyThread ? (
          <div className="flex-1 overflow-y-auto px-5 py-8 flex flex-col items-center justify-center">
            <div className="w-full max-w-[660px] flex flex-col items-center">
              <div className="w-14 h-14 rounded-[6px] bg-surface border border-border-default flex items-center justify-center mb-3">
                <img
                  src={portraitSrc}
                  alt=""
                  width={48}
                  height={48}
                  className="w-12 h-12 pixelated object-contain"
                />
              </div>
              <h2 className="text-[18px] font-semibold text-ink-primary text-center">
                What are we working on, {displayName}?
              </h2>
              <p className="text-[13px] text-ink-secondary mt-1 mb-5 text-center max-w-[420px]">
                Ask about your dashboard, talk through a plan, or paste an image to look at
                together.
              </p>

              {renderComposer()}

              <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    disabled={!activeThreadId || streaming.active}
                    onClick={() => void submitPrompt(prompt, [])}
                    className="h-8 px-3 rounded-[4px] bg-surface border border-border-default text-[12px] text-ink-secondary hover:text-ink-primary hover:border-border-focus hover:bg-hover active:scale-[0.98] transition-colors cursor-pointer disabled:opacity-45"
                  >
                    {prompt}
                  </button>
                ))}
              </div>

              {streaming.error && (
                <div
                  role="alert"
                  className="mt-4 w-full rounded-[6px] border border-danger/50 px-3 py-2 text-[12px] text-danger flex items-center gap-2"
                  style={{ backgroundColor: "var(--color-status-danger-muted)" }}
                >
                  <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                  <span>{streaming.error}</span>
                </div>
              )}
            </div>
          </div>
        ) : (
          <>
            <div className="flex-1 overflow-y-auto py-5">
              <div className="w-full max-w-[780px] mx-auto px-5 min-h-full flex flex-col">
                {loadingMessages && messages.length === 0 ? (
                  <div className="flex-1 flex items-center justify-center">
                    <p className="text-[12px] text-ink-muted">Loading conversation...</p>
                  </div>
                ) : (
                  <div className="space-y-5">
                    {messages.map((msg) => {
                      if (msg.role === "user") {
                        return (
                          <div key={msg.id} className="flex justify-end">
                            <div className="max-w-[82%] rounded-[6px] bg-surface border border-border-default px-3.5 py-2.5 text-[13px] text-ink-primary">
                              {msg.attachments.length > 0 && (
                                <div className="flex flex-wrap gap-1.5 mb-2">
                                  {msg.attachments.map((attachment, idx) => (
                                    <span
                                      key={`${msg.id}-att-${idx}`}
                                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[4px] bg-inset border border-border-subtle text-[11px] text-ink-secondary"
                                    >
                                      <ImageIcon className="w-3 h-3 text-ink-muted shrink-0" />
                                      <span className="truncate max-w-[180px]">
                                        {attachment.name || "Attached image"}
                                      </span>
                                    </span>
                                  ))}
                                </div>
                              )}
                              {msg.content.trim().length > 0 && (
                                <p className="whitespace-pre-wrap break-words leading-[1.5]">
                                  {msg.content}
                                </p>
                              )}
                            </div>
                          </div>
                        );
                      }

                      return (
                        <div key={msg.id} className="flex items-start gap-3">
                          <div className="w-[34px] h-[34px] rounded-[4px] bg-surface border border-border-default flex items-center justify-center shrink-0 mt-0.5 overflow-hidden">
                            <img
                              src={portraitSrc}
                              alt=""
                              width={32}
                              height={32}
                              className="w-8 h-8 pixelated object-contain"
                            />
                          </div>
                          <div className="min-w-0 flex-1 space-y-1.5">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-[12px] font-semibold text-ink-primary">
                                {companionName}
                              </span>
                              {msg.tool_badges.map((badge, idx) => (
                                <span
                                  key={`${msg.id}-badge-${idx}`}
                                  className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-[10px] font-medium text-ink-muted"
                                >
                                  {badge}
                                </span>
                              ))}
                            </div>
                            <MarkdownMessage content={msg.content} justified />
                            {msg.actions.length > 0 && (
                              <ActionBannerList
                                actions={msg.actions}
                                busyActionIds={busyActionIds}
                                onConfirm={onConfirmAction}
                                onCancel={onCancelAction}
                                onUndo={onUndoAction}
                              />
                            )}
                          </div>
                        </div>
                      );
                    })}

                    {showStreamingBubble && (
                      <div className="flex items-start gap-3">
                        <div className="w-[34px] h-[34px] rounded-[4px] bg-surface border border-border-default flex items-center justify-center shrink-0 mt-0.5 overflow-hidden">
                          <img
                            src={portraitSrc}
                            alt=""
                            width={32}
                            height={32}
                            className="w-8 h-8 pixelated object-contain"
                          />
                        </div>
                        <div className="min-w-0 flex-1 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-[12px] font-semibold text-ink-primary">
                              {companionName}
                            </span>
                            {streaming.toolBadges.map((badge, idx) => (
                              <span
                                key={`stream-badge-${idx}`}
                                className="px-1.5 py-0.5 rounded-[2px] bg-inset border border-border-subtle text-[10px] font-medium text-ink-muted"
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
                            <MarkdownMessage content={streaming.partialText} justified />
                          ) : (
                            !streaming.activityLabel && (
                              <p className="text-[12px] text-ink-muted animate-pulse">
                                Thinking this through...
                              </p>
                            )
                          )}
                        </div>
                      </div>
                    )}

                    {streaming.error && (
                      <div
                        role="alert"
                        className="rounded-[6px] border border-danger/50 px-3 py-2 text-[12px] text-danger flex items-center gap-2"
                        style={{ backgroundColor: "var(--color-status-danger-muted)" }}
                      >
                        <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                        <span>{streaming.error}</span>
                      </div>
                    )}
                  </div>
                )}

                <div ref={messagesEndRef} />
              </div>
            </div>

            <div className="shrink-0">
              <div className="w-full max-w-[780px] mx-auto px-5 pb-4 pt-2">
                {renderComposer()}
              </div>
            </div>
          </>
        )}
      </section>

      <ChatStudioRail
        collapsed={rightRailCollapsed}
        onToggleCollapse={() => setRightRailCollapsed((prev) => !prev)}
        minutesOfDay={minutesOfDay}
        manifest={manifest}
        companionState={companionState}
        lampOn={effectiveLampOn}
        onToggleLamp={() => setLampOverride(!effectiveLampOn)}
      />
    </div>
  );
}
