import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  abortChat,
  cancelChatAction,
  confirmChatAction,
  createChatThread,
  deleteChatThread,
  fetchChatThreads,
  fetchThreadMessages,
  prewarmChat,
  renameChatThread,
  resetQuickChatThread,
  streamThreadMessage,
  undoChatAction,
  type ChatAttachmentMeta,
  type ChatMessage,
  type ChatStreamEvent,
  type ChatThread,
  type CompanionActionPublic,
  type SendChatOptions,
} from "../../api/chat";
import { subscribeLiveEvents } from "../../api/events";
import type { CompanionNudgePayload, NudgeTier } from "../../api/heartbeat";
import type { CompanionMood } from "../../api/preferences";

export interface StreamingState {
  active: boolean;
  threadId: string | null;
  partialText: string;
  activityLabel: string | null;
  toolBadges: string[];
  error: string | null;
}

export interface UseCompanionChatOptions {
  enabled: boolean;
  onDashboardMutated: () => void;
  onExtensionUpdated?: (extensionId: string) => void;
  onCompanionSignal?: (signal: { mood: CompanionMood; perch: string | null }) => void;
  onCompanionNudge?: (nudge: CompanionNudgePayload) => void;
}

export interface CompanionChatState {
  threads: ChatThread[];
  quickChatThreadId: string | null;
  activeThreadId: string | null;
  messagesByThread: Record<string, ChatMessage[]>;
  quickChatMessages: ChatMessage[];
  activeThreadMessages: ChatMessage[];
  loadingThreadId: string | null;
  streaming: StreamingState;
  busyActionIds: Record<string, boolean>;
  suggestFullChat: boolean;
  liveMood: CompanionMood | null;
  selectThread: (threadId: string) => Promise<void>;
  createNewThread: (title?: string) => Promise<ChatThread>;
  startNewQuickChat: () => Promise<ChatThread | null>;
  renameThreadById: (threadId: string, title: string) => Promise<void>;
  deleteThreadById: (threadId: string) => Promise<void>;
  sendMessage: (threadId: string, content: string, options?: SendChatOptions) => Promise<void>;
  stopStreaming: () => Promise<void>;
  confirmAction: (actionId: string) => Promise<void>;
  cancelAction: (actionId: string) => Promise<void>;
  undoAction: (actionId: string) => Promise<void>;
  dismissSuggestFullChat: () => void;
  clearStreamingError: () => void;
}

const THINKING_ACTIVITY_LABEL = "Thinking this through...";
const EMPTY_MESSAGES: ChatMessage[] = [];

const INITIAL_STREAMING_STATE: StreamingState = {
  active: false,
  threadId: null,
  partialText: "",
  activityLabel: null,
  toolBadges: [],
  error: null,
};

const VALID_COMPANION_MOODS: readonly CompanionMood[] = [
  "idle",
  "happy",
  "alert",
  "thinking",
  "watching_city",
  "sleeping",
  "talking",
];

function parseCompanionMood(value: unknown): CompanionMood | null {
  if (typeof value !== "string") {
    return null;
  }
  for (const mood of VALID_COMPANION_MOODS) {
    if (mood === value) {
      return mood;
    }
  }
  return null;
}

function parseNudgeTier(value: unknown): NudgeTier {
  if (value === "ambient" || value === "gentle" || value === "important") {
    return value;
  }
  return "gentle";
}

function parseCompanionNudge(data: Record<string, unknown>): CompanionNudgePayload | null {
  const eventId = typeof data.event_id === "string" ? data.event_id : "";
  const message = typeof data.message === "string" ? data.message.trim() : "";
  if (!eventId || !message) {
    return null;
  }
  return {
    event_id: eventId,
    topic: typeof data.topic === "string" ? data.topic : null,
    tier: parseNudgeTier(data.tier),
    message,
    mood: parseCompanionMood(data.mood) ?? "alert",
    card_id: typeof data.card_id === "string" ? data.card_id : null,
    card_title: typeof data.card_title === "string" ? data.card_title : null,
    trigger_id: typeof data.trigger_id === "string" ? data.trigger_id : null,
    trigger_label: typeof data.trigger_label === "string" ? data.trigger_label : null,
    companion_id: typeof data.companion_id === "string" ? data.companion_id : "default",
    companion_name: typeof data.companion_name === "string" ? data.companion_name : "Companion",
    created_at:
      typeof data.created_at === "string" ? data.created_at : new Date().toISOString(),
  };
}

function orderThreads(threads: ChatThread[]): ChatThread[] {
  const pinned: ChatThread[] = [];
  const regular: ChatThread[] = [];
  for (const thread of threads) {
    if (thread.is_default_quick_chat) {
      pinned.push(thread);
    } else {
      regular.push(thread);
    }
  }
  return [...pinned, ...regular];
}

function findQuickChatThread(threads: ChatThread[]): ChatThread | null {
  return threads.find((thread) => thread.is_default_quick_chat) ?? threads[0] ?? null;
}

function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === "AbortError") ||
    (error instanceof Error && error.name === "AbortError")
  );
}

function replaceActionInMessages(
  messagesByThread: Record<string, ChatMessage[]>,
  updatedAction: CompanionActionPublic,
): Record<string, ChatMessage[]> {
  let changed = false;
  const next: Record<string, ChatMessage[]> = {};

  for (const [threadId, messages] of Object.entries(messagesByThread)) {
    let threadChanged = false;
    const nextMessages = messages.map((message) => {
      if (message.actions.length === 0) {
        return message;
      }
      let messageChanged = false;
      const nextActions = message.actions.map((action) => {
        if (action.id === updatedAction.id) {
          messageChanged = true;
          return updatedAction;
        }
        return action;
      });
      if (!messageChanged) {
        return message;
      }
      threadChanged = true;
      return { ...message, actions: nextActions };
    });
    if (threadChanged) {
      changed = true;
      next[threadId] = nextMessages;
    } else {
      next[threadId] = messages;
    }
  }

  return changed ? next : messagesByThread;
}

export function useCompanionChat({
  enabled,
  onDashboardMutated,
  onExtensionUpdated,
  onCompanionSignal,
  onCompanionNudge,
}: UseCompanionChatOptions): CompanionChatState {
  const [threads, setThreads] = useState<ChatThread[]>([]);
  const [quickChatThreadId, setQuickChatThreadId] = useState<string | null>(null);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messagesByThread, setMessagesByThread] = useState<Record<string, ChatMessage[]>>({});
  const [loadingThreadId, setLoadingThreadId] = useState<string | null>(null);
  const [streaming, setStreaming] = useState<StreamingState>(INITIAL_STREAMING_STATE);
  const [busyActionIds, setBusyActionIds] = useState<Record<string, boolean>>({});
  const [suggestFullChat, setSuggestFullChat] = useState(false);
  const [liveMood, setLiveMood] = useState<CompanionMood | null>(null);

  const onDashboardMutatedRef = useRef(onDashboardMutated);
  const onExtensionUpdatedRef = useRef(onExtensionUpdated);
  const onCompanionSignalRef = useRef(onCompanionSignal);
  const onCompanionNudgeRef = useRef(onCompanionNudge);
  const enabledRef = useRef(enabled);
  const abortControllerRef = useRef<AbortController | null>(null);
  const streamingActiveRef = useRef(false);
  const busyActionsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    onDashboardMutatedRef.current = onDashboardMutated;
  }, [onDashboardMutated]);

  useEffect(() => {
    onExtensionUpdatedRef.current = onExtensionUpdated;
  }, [onExtensionUpdated]);

  useEffect(() => {
    onCompanionSignalRef.current = onCompanionSignal;
  }, [onCompanionSignal]);

  useEffect(() => {
    onCompanionNudgeRef.current = onCompanionNudge;
  }, [onCompanionNudge]);

  useEffect(() => {
    enabledRef.current = enabled;
  }, [enabled]);

  useEffect(() => {
    if (!enabled) {
      abortControllerRef.current?.abort();
      abortControllerRef.current = null;
      streamingActiveRef.current = false;
      busyActionsRef.current.clear();
      setThreads([]);
      setQuickChatThreadId(null);
      setActiveThreadId(null);
      setMessagesByThread({});
      setLoadingThreadId(null);
      setStreaming(INITIAL_STREAMING_STATE);
      setBusyActionIds({});
      setSuggestFullChat(false);
      setLiveMood(null);
      return;
    }

    let cancelled = false;
    void prewarmChat().catch(() => undefined);

    const unsubscribe = subscribeLiveEvents((event) => {
      if (cancelled) {
        return;
      }
      if (event.event === "dashboard_updated") {
        onDashboardMutatedRef.current();
        return;
      }
      if (event.event === "extension_updated") {
        const extensionId =
          typeof event.data.extension_id === "string" ? event.data.extension_id : "";
        onExtensionUpdatedRef.current?.(extensionId);
        return;
      }
      if (event.event === "companion_mood") {
        const mood = parseCompanionMood(event.data.mood);
        if (!mood) {
          return;
        }
        const perch = typeof event.data.perch === "string" ? event.data.perch : null;
        setLiveMood(mood);
        onCompanionSignalRef.current?.({ mood, perch });
        return;
      }
      if (event.event === "companion_nudge") {
        const nudge = parseCompanionNudge(event.data);
        if (nudge) {
          setLiveMood(nudge.mood);
          onCompanionNudgeRef.current?.(nudge);
        }
      }
    });

    void (async () => {
      try {
        const loadedThreads = orderThreads(await fetchChatThreads());
        if (cancelled) {
          return;
        }
        setThreads(loadedThreads);
        const quickChatThread = findQuickChatThread(loadedThreads);
        const quickId = quickChatThread?.id ?? null;
        setQuickChatThreadId(quickId);
        setActiveThreadId((current) => current ?? quickId);

        if (quickId) {
          setLoadingThreadId(quickId);
          try {
            const messages = await fetchThreadMessages(quickId);
            if (!cancelled) {
              setMessagesByThread((prev) => ({ ...prev, [quickId]: messages }));
            }
          } finally {
            if (!cancelled) {
              setLoadingThreadId((current) => (current === quickId ? null : current));
            }
          }
        }
      } catch {
        // Leave initial state empty if bootstrap fails.
      }
    })();

    return () => {
      cancelled = true;
      unsubscribe();
      abortControllerRef.current?.abort();
      abortControllerRef.current = null;
      streamingActiveRef.current = false;
    };
  }, [enabled]);

  const selectThread = useCallback(async (threadId: string): Promise<void> => {
    setActiveThreadId(threadId);
    setLoadingThreadId(threadId);
    try {
      const messages = await fetchThreadMessages(threadId);
      if (enabledRef.current) {
        setMessagesByThread((prev) => ({ ...prev, [threadId]: messages }));
      }
    } finally {
      setLoadingThreadId((current) => (current === threadId ? null : current));
    }
  }, []);

  const createNewThread = useCallback(async (title?: string): Promise<ChatThread> => {
    const created = await createChatThread(title);
    setThreads((prev) => {
      const remaining = prev.filter((thread) => thread.id !== created.id);
      return orderThreads([created, ...remaining]);
    });
    setMessagesByThread((prev) => ({ ...prev, [created.id]: [] }));
    setActiveThreadId(created.id);
    return created;
  }, []);

  const startNewQuickChat = useCallback(async (): Promise<ChatThread | null> => {
    if (streamingActiveRef.current) {
      return null;
    }
    const fresh = await resetQuickChatThread();
    const loadedThreads = await fetchChatThreads().catch(() => null);
    setThreads((prev) => {
      if (loadedThreads) {
        return orderThreads(loadedThreads);
      }
      const remaining = prev.filter((thread) => thread.id !== fresh.id);
      return orderThreads([fresh, ...remaining]);
    });
    setQuickChatThreadId(fresh.id);
    setMessagesByThread((prev) => ({ ...prev, [fresh.id]: [] }));
    setSuggestFullChat(false);
    setStreaming((prev) => (prev.error === null ? prev : { ...prev, error: null }));
    return fresh;
  }, []);

  const renameThreadById = useCallback(async (threadId: string, title: string): Promise<void> => {
    const updated = await renameChatThread(threadId, title);
    setThreads((prev) => prev.map((thread) => (thread.id === threadId ? updated : thread)));
  }, []);

  const deleteThreadById = useCallback(
    async (threadId: string): Promise<void> => {
      await deleteChatThread(threadId);
      setThreads((prev) => prev.filter((thread) => thread.id !== threadId));
      setMessagesByThread((prev) => {
        if (!(threadId in prev)) {
          return prev;
        }
        const next = { ...prev };
        delete next[threadId];
        return next;
      });
      setActiveThreadId((current) =>
        current === threadId
          ? quickChatThreadId !== threadId
            ? quickChatThreadId
            : null
          : current,
      );
    },
    [quickChatThreadId],
  );

  const sendMessage = useCallback(
    async (threadId: string, content: string, options?: SendChatOptions): Promise<void> => {
      const trimmed = content.trim();
      if (!trimmed || streamingActiveRef.current) {
        return;
      }

      const optimisticId = `optimistic-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const optimisticAttachments: ChatAttachmentMeta[] = (options?.images ?? []).map((image) => ({
        name: image.name,
        mime_type: image.mime_type,
      }));
      const optimisticMessage: ChatMessage = {
        id: optimisticId,
        user_id: "",
        thread_id: threadId,
        role: "user",
        content: trimmed,
        attachments: optimisticAttachments,
        tool_badges: [],
        actions: [],
        created_at: new Date().toISOString(),
      };

      setMessagesByThread((prev) => ({
        ...prev,
        [threadId]: [...(prev[threadId] ?? []), optimisticMessage],
      }));

      const abortController = new AbortController();
      abortControllerRef.current = abortController;
      streamingActiveRef.current = true;

      setStreaming({
        active: true,
        threadId,
        partialText: "",
        activityLabel: null,
        toolBadges: [],
        error: null,
      });

      let receivedDone = false;
      let receivedError = false;

      const handleEvent = (event: ChatStreamEvent): void => {
        switch (event.type) {
          case "thinking_start":
            setStreaming((prev) => ({
              ...prev,
              activityLabel: THINKING_ACTIVITY_LABEL,
            }));
            break;
          case "thinking_end":
            setStreaming((prev) => ({
              ...prev,
              activityLabel:
                prev.activityLabel === THINKING_ACTIVITY_LABEL ? null : prev.activityLabel,
            }));
            break;
          case "tool_start":
            setStreaming((prev) => ({
              ...prev,
              activityLabel: event.tool_label ? `${event.tool_label}...` : "Working...",
            }));
            break;
          case "tool_end":
            setStreaming((prev) => {
              const label = event.tool_label;
              const nextBadges =
                label && !prev.toolBadges.includes(label)
                  ? [...prev.toolBadges, label]
                  : prev.toolBadges;
              return {
                ...prev,
                activityLabel: null,
                toolBadges: nextBadges,
              };
            });
            break;
          case "token":
            setStreaming((prev) => ({
              ...prev,
              partialText: prev.partialText + event.text,
              activityLabel: null,
            }));
            break;
          case "companion_signal":
            if (event.mood) {
              setLiveMood(event.mood);
              onCompanionSignalRef.current?.({
                mood: event.mood,
                perch: event.perch,
              });
            }
            break;
          case "done": {
            receivedDone = true;
            const turn = event.turn;
            if (turn) {
              setMessagesByThread((prev) => {
                const existing = prev[threadId] ?? [];
                let replaced = false;
                const updated = existing.map((message) => {
                  if (message.id === optimisticId) {
                    replaced = true;
                    return turn.user_message;
                  }
                  return message;
                });
                if (!replaced) {
                  updated.push(turn.user_message);
                }
                updated.push(turn.assistant_message);
                return {
                  ...prev,
                  [threadId]: updated,
                };
              });

              if (options?.surface === "speech_box" && turn.suggest_full_chat) {
                setSuggestFullChat(true);
              }
            }
            void fetchChatThreads()
              .then((loaded) => {
                if (enabledRef.current) {
                  setThreads(orderThreads(loaded));
                }
              })
              .catch(() => undefined);
            if (event.dashboard_mutated) {
              onDashboardMutatedRef.current();
            }
            break;
          }
          case "error":
            receivedError = true;
            setStreaming((prev) => ({
              ...prev,
              active: false,
              activityLabel: null,
              error: event.error ?? "Could not finish that reply.",
            }));
            break;
        }
      };

      try {
        await streamThreadMessage(
          threadId,
          trimmed,
          handleEvent,
          options,
          abortController.signal,
        );

        if (!receivedError) {
          setStreaming(INITIAL_STREAMING_STATE);
          if (!receivedDone && enabledRef.current) {
            void fetchThreadMessages(threadId)
              .then((messages) => {
                if (enabledRef.current) {
                  setMessagesByThread((prev) => ({ ...prev, [threadId]: messages }));
                }
              })
              .catch(() => undefined);
          }
        }
      } catch (error: unknown) {
        if (isAbortError(error)) {
          setStreaming(INITIAL_STREAMING_STATE);
          if (enabledRef.current) {
            void fetchThreadMessages(threadId)
              .then((messages) => {
                if (enabledRef.current) {
                  setMessagesByThread((prev) => ({ ...prev, [threadId]: messages }));
                }
              })
              .catch(() => undefined);
          }
        } else {
          const message =
            error instanceof Error && error.message
              ? error.message
              : "Could not finish that reply.";
          setStreaming({
            active: false,
            threadId: null,
            partialText: "",
            activityLabel: null,
            toolBadges: [],
            error: message,
          });
        }
      } finally {
        if (abortControllerRef.current === abortController) {
          abortControllerRef.current = null;
        }
        streamingActiveRef.current = false;
      }
    },
    [],
  );

  const stopStreaming = useCallback(async (): Promise<void> => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setStreaming((prev) =>
      prev.active ? { ...prev, active: false, activityLabel: null } : prev,
    );
    await abortChat().catch(() => undefined);
  }, []);

  const runActionMutation = useCallback(
    async (
      actionId: string,
      mutate: (id: string) => Promise<CompanionActionPublic>,
      notifyDashboard: boolean,
    ): Promise<void> => {
      if (busyActionsRef.current.has(actionId)) {
        return;
      }
      busyActionsRef.current.add(actionId);
      setBusyActionIds((prev) => ({ ...prev, [actionId]: true }));
      try {
        const updated = await mutate(actionId);
        if (enabledRef.current) {
          setMessagesByThread((prev) => replaceActionInMessages(prev, updated));
          if (notifyDashboard) {
            onDashboardMutatedRef.current();
          }
        }
      } finally {
        busyActionsRef.current.delete(actionId);
        setBusyActionIds((prev) => {
          if (!(actionId in prev)) {
            return prev;
          }
          const next = { ...prev };
          delete next[actionId];
          return next;
        });
      }
    },
    [],
  );

  const confirmAction = useCallback(
    async (actionId: string): Promise<void> =>
      runActionMutation(actionId, confirmChatAction, true),
    [runActionMutation],
  );

  const cancelAction = useCallback(
    async (actionId: string): Promise<void> =>
      runActionMutation(actionId, cancelChatAction, false),
    [runActionMutation],
  );

  const undoAction = useCallback(
    async (actionId: string): Promise<void> =>
      runActionMutation(actionId, undoChatAction, true),
    [runActionMutation],
  );

  const dismissSuggestFullChat = useCallback(() => {
    setSuggestFullChat(false);
  }, []);

  const clearStreamingError = useCallback(() => {
    setStreaming((prev) => (prev.error === null ? prev : { ...prev, error: null }));
  }, []);

  const quickChatMessages = useMemo(
    () =>
      quickChatThreadId
        ? (messagesByThread[quickChatThreadId] ?? EMPTY_MESSAGES)
        : EMPTY_MESSAGES,
    [messagesByThread, quickChatThreadId],
  );

  const activeThreadMessages = useMemo(
    () =>
      activeThreadId ? (messagesByThread[activeThreadId] ?? EMPTY_MESSAGES) : EMPTY_MESSAGES,
    [activeThreadId, messagesByThread],
  );

  return {
    threads,
    quickChatThreadId,
    activeThreadId,
    messagesByThread,
    quickChatMessages,
    activeThreadMessages,
    loadingThreadId,
    streaming,
    busyActionIds,
    suggestFullChat,
    liveMood,
    selectThread,
    createNewThread,
    startNewQuickChat,
    renameThreadById,
    deleteThreadById,
    sendMessage,
    stopStreaming,
    confirmAction,
    cancelAction,
    undoAction,
    dismissSuggestFullChat,
    clearStreamingError,
  };
}
