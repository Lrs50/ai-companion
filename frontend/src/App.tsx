import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  type CardConfig,
  type CardLayoutItem,
  type CardTrigger,
  type CompanionNudgePayload,
  createCard,
  createSpace,
  type DashboardCard,
  type DashboardSpace,
  deleteCard,
  deleteSpace,
  type EventOutcome,
  type ExtensionCatalogItem,
  fetchAllTriggers,
  fetchCards,
  fetchCompanionManifest,
  fetchExtensions,
  fetchMe,
  fetchMemories,
  fetchPreferences,
  fetchSpaces,
  logoutUser,
  renameSpace,
  runHeartbeatCheck,
  saveMemory,
  saveSpaceLayout,
  type SendChatOptions,
  submitEventFeedback,
  syncAllExtensions,
  updateCard,
  updatePreferences,
  type UpdatePreferencesInput,
  type User,
  type UserMemory,
  type UserPreferences,
} from "./api";
import { AuthScreen } from "./features/auth/AuthScreen";
import { ChatPage } from "./features/chat/ChatPage";
import { DashboardChatDrawer } from "./features/chat/DashboardChatDrawer";
import { useCompanionChat } from "./features/chat/useCompanionChat";
import { CompanionOverlay } from "./features/companion/CompanionOverlay";
import type { CompanionManifest, CompanionStateName } from "./features/companion/types";
import { CardCatalogDrawer } from "./features/dashboard/CardCatalogDrawer";
import { DashboardGrid } from "./features/dashboard/DashboardGrid";
import { SettingsModal } from "./features/dashboard/SettingsModal";
import { TopBar } from "./features/dashboard/TopBar";
import { NudgeToast } from "./features/notifications/NudgeToast";
import { getSkyPhase, getSkyPhaseVisual } from "./features/skyline/celestial";
import { LivingSkyline } from "./features/skyline/LivingSkyline";

const BROWSER_NOTIFICATIONS_KEY = "ai_companion_browser_notifications";

function readBrowserNotificationsPref(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  return window.localStorage.getItem(BROWSER_NOTIFICATIONS_KEY) === "1";
}

type AppView = "dashboard" | "chat";
type DashboardChatMode = "closed" | "bubble" | "drawer";

function getInitialView(): AppView {
  if (typeof window !== "undefined" && window.location.hash === "#chat") {
    return "chat";
  }
  return "dashboard";
}

function getCurrentMinutesOfDay(): number {
  const now = new Date();
  return now.getHours() * 60 + now.getMinutes();
}

function findNextCardPosition(
  existingCards: DashboardCard[],
  w: number,
  h: number,
): { x: number; y: number } {
  const overlaps = (x: number, y: number) =>
    existingCards.some(
      (c) => x < c.x + c.w && x + w > c.x && y < c.y + c.h && y + h > c.y,
    );

  for (let y = 0; y < 60; y += 1) {
    for (let x = 0; x <= 12 - w; x += 1) {
      if (!overlaps(x, y)) {
        return { x, y };
      }
    }
  }
  const maxY = existingCards.reduce((acc, c) => Math.max(acc, c.y + c.h), 0);
  return { x: 0, y: maxY };
}

export function App() {
  const [authChecking, setAuthChecking] = useState(true);
  const [user, setUser] = useState<User | null>(null);
  const [activeView, setActiveView] = useState<AppView>(getInitialView);

  const [manifest, setManifest] = useState<CompanionManifest | null>(null);
  const [preferences, setPreferences] = useState<UserPreferences | null>(null);
  const [spaces, setSpaces] = useState<DashboardSpace[]>([]);
  const [activeSpaceId, setActiveSpaceId] = useState<string | null>(null);
  const [cards, setCards] = useState<DashboardCard[]>([]);
  const [memories, setMemories] = useState<UserMemory[]>([]);
  const [triggers, setTriggers] = useState<CardTrigger[]>([]);
  const [extensions, setExtensions] = useState<ExtensionCatalogItem[]>([]);
  const [extensionRefreshVersion, setExtensionRefreshVersion] = useState(0);
  const [syncingAllExtensions, setSyncingAllExtensions] = useState(false);
  const [oauthNotice, setOAuthNotice] = useState<string | null>(null);
  const [activeNudges, setActiveNudges] = useState<CompanionNudgePayload[]>([]);
  const [busyNudgeId, setBusyNudgeId] = useState<string | null>(null);
  const [browserNotificationsEnabled, setBrowserNotificationsEnabled] = useState<boolean>(
    readBrowserNotificationsPref,
  );
  const [browserNotificationStatus, setBrowserNotificationStatus] = useState<string | null>(null);

  const [customizeMode, setCustomizeMode] = useState(false);
  const [catalogOpen, setCatalogOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [skylineCompact, setSkylineCompact] = useState(false);
  const [dashboardChatMode, setDashboardChatMode] = useState<DashboardChatMode>("closed");

  const [liveMinutes, setLiveMinutes] = useState<number>(getCurrentMinutesOfDay);
  const [previewMinutes, setPreviewMinutes] = useState<number | null>(null);
  const [requestedPerch, setRequestedPerch] = useState<{
    spot: "skyline_ledge" | "cozy_corner";
    seq: number;
  } | null>(null);
  const [catStatus, setCatStatus] = useState<{
    companionName: string;
    perchLabel: string;
    state: CompanionStateName;
  }>({ companionName: "Nebi", perchLabel: "Window sill", state: "idle" });

  const sillRef = useRef<HTMLDivElement | null>(null);
  const activeSpaceIdRef = useRef<string | null>(activeSpaceId);
  activeSpaceIdRef.current = activeSpaceId;

  const selectView = useCallback((view: AppView) => {
    setActiveView(view);
    if (typeof window !== "undefined") {
      const targetHash = view === "chat" ? "#chat" : "#dashboard";
      if (window.location.hash !== targetHash) {
        window.history.replaceState(null, "", targetHash);
      }
    }
  }, []);

  useEffect(() => {
    function handleHashChange() {
      setActiveView(window.location.hash === "#chat" ? "chat" : "dashboard");
    }
    window.addEventListener("hashchange", handleHashChange);
    return () => window.removeEventListener("hashchange", handleHashChange);
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setLiveMinutes(getCurrentMinutesOfDay());
    }, 30000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    let active = true;
    fetchMe()
      .then((loadedUser) => {
        if (active) {
          setUser(loadedUser);
        }
      })
      .catch(() => {
        if (active) {
          setUser(null);
        }
      })
      .finally(() => {
        if (active) {
          setAuthChecking(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const loadWorkspaceData = useCallback(async () => {
    const [loadedSpaces, loadedMemories, loadedTriggers, loadedExtensions] = await Promise.all([
      fetchSpaces(),
      fetchMemories(),
      fetchAllTriggers(),
      fetchExtensions(),
    ]);
    setSpaces(loadedSpaces);
    setMemories(loadedMemories);
    setTriggers(loadedTriggers);
    setExtensions(loadedExtensions);
    setExtensionRefreshVersion((prev) => prev + 1);

    const currentSpaceId = activeSpaceIdRef.current;
    const resolvedSpaceId =
      currentSpaceId && loadedSpaces.some((space) => space.id === currentSpaceId)
        ? currentSpaceId
        : (loadedSpaces[0]?.id ?? null);

    setActiveSpaceId(resolvedSpaceId);
    if (resolvedSpaceId) {
      const loadedCards = await fetchCards(resolvedSpaceId);
      setCards(loadedCards);
    } else {
      setCards([]);
    }
  }, []);

  const refreshTriggers = useCallback(async () => {
    const loadedTriggers = await fetchAllTriggers();
    setTriggers(loadedTriggers);
  }, []);

  const refreshExtensions = useCallback(async () => {
    const loadedExtensions = await fetchExtensions();
    setExtensions(loadedExtensions);
    setExtensionRefreshVersion((prev) => prev + 1);
  }, []);

  const handleSyncAllExtensions = useCallback(async () => {
    if (syncingAllExtensions) {
      return;
    }
    setSyncingAllExtensions(true);
    try {
      await syncAllExtensions();
      await refreshExtensions();
    } finally {
      setSyncingAllExtensions(false);
    }
  }, [refreshExtensions, syncingAllExtensions]);

  useEffect(() => {
    if (!user || typeof window === "undefined") {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const oauthState = params.get("oauth");
    if (!oauthState) {
      return;
    }
    const extId = params.get("extension");
    const reason = params.get("reason");
    if (oauthState === "connected") {
      setOAuthNotice(extId ? `Connected ${extId} account.` : "Account connected.");
    } else {
      setOAuthNotice(reason ? `Connection failed: ${reason}` : "Account connection failed.");
    }
    setCatalogOpen(true);
    void refreshExtensions();
    const cleanUrl = `${window.location.pathname}${window.location.hash}`;
    window.history.replaceState(null, "", cleanUrl);
  }, [refreshExtensions, user]);

  const browserNotificationsRef = useRef(browserNotificationsEnabled);
  browserNotificationsRef.current = browserNotificationsEnabled;

  const pushNudge = useCallback((nudge: CompanionNudgePayload) => {
    setActiveNudges((prev) => {
      if (prev.some((item) => item.event_id === nudge.event_id)) {
        return prev;
      }
      return [nudge, ...prev].slice(0, 5);
    });
    if (
      browserNotificationsRef.current &&
      typeof window !== "undefined" &&
      "Notification" in window &&
      window.Notification.permission === "granted"
    ) {
      new window.Notification(nudge.companion_name, {
        body: nudge.message,
      });
    }
  }, []);

  const handleDashboardMutated = useCallback(() => {
    void loadWorkspaceData();
  }, [loadWorkspaceData]);

  const handleCompanionSignal = useCallback(
    (signal: { mood: string; perch: string | null }) => {
      if (signal.perch === "skyline_ledge" || signal.perch === "cozy_corner") {
        const spot = signal.perch;
        setRequestedPerch((prev) => ({ spot, seq: (prev?.seq ?? 0) + 1 }));
      }
    },
    [],
  );

  const chat = useCompanionChat({
    enabled: Boolean(user),
    onDashboardMutated: handleDashboardMutated,
    onCompanionSignal: handleCompanionSignal,
    onCompanionNudge: pushNudge,
  });

  useEffect(() => {
    if (!user) {
      setSpaces([]);
      setActiveSpaceId(null);
      setCards([]);
      setMemories([]);
      setTriggers([]);
      setActiveNudges([]);
      setPreferences(null);
      setManifest(null);
      return;
    }

    let active = true;
    void loadWorkspaceData();

    fetchPreferences()
      .then((prefs) => {
        if (active) {
          setPreferences(prefs);
        }
        return fetchCompanionManifest(prefs.active_companion_id);
      })
      .catch(() => fetchCompanionManifest("nebi"))
      .then((loadedManifest) => {
        if (active) {
          setManifest(loadedManifest);
          setCatStatus((prev) => ({ ...prev, companionName: loadedManifest.name }));
        }
      })
      .catch(() => undefined);

    return () => {
      active = false;
    };
  }, [user, loadWorkspaceData]);

  useEffect(() => {
    if (!user || !activeSpaceId) {
      setCards([]);
      return;
    }
    let active = true;
    fetchCards(activeSpaceId)
      .then((loadedCards) => {
        if (active) {
          setCards(loadedCards);
        }
      })
      .catch(() => {
        if (active) {
          setCards([]);
        }
      });
    return () => {
      active = false;
    };
  }, [user, activeSpaceId]);

  const handleCatStatusChange = useCallback(
    (status: { companionName: string; perchLabel: string; state: CompanionStateName }) => {
      setCatStatus(status);
    },
    [],
  );

  const handleOpenFullChat = useCallback(() => {
    chat.dismissSuggestFullChat();
    setDashboardChatMode("closed");
    if (chat.quickChatThreadId) {
      void chat.selectThread(chat.quickChatThreadId);
    }
    selectView("chat");
  }, [chat, selectView]);

  const handleDockToDrawer = useCallback(() => {
    chat.dismissSuggestFullChat();
    setDashboardChatMode("drawer");
  }, [chat]);

  const handleSendQuickChat = useCallback(
    async (content: string, options?: SendChatOptions) => {
      let threadId = chat.quickChatThreadId;
      if (!threadId) {
        const created = await chat.createNewThread("Quick Chat");
        threadId = created.id;
      }
      await chat.sendMessage(threadId, content, {
        surface: "speech_box",
        web_search: true,
        ...options,
      });
    },
    [chat],
  );

  const handleAskCompanion = useCallback(
    (prompt: string) => {
      const trimmed = prompt.trim();
      if (!trimmed) {
        return;
      }
      chat.dismissSuggestFullChat();
      setDashboardChatMode("drawer");
      void handleSendQuickChat(trimmed, { surface: "chat_page" });
    },
    [chat, handleSendQuickChat],
  );

  const handleCreateTalk = useCallback(async () => {
    await chat.createNewThread();
  }, [chat]);

  const triggersByCardId = useMemo(() => {
    const grouped: Record<string, CardTrigger[]> = {};
    for (const trigger of triggers) {
      const existing = grouped[trigger.card_id];
      if (existing) {
        existing.push(trigger);
      } else {
        grouped[trigger.card_id] = [trigger];
      }
    }
    return grouped;
  }, [triggers]);

  const handleNudgeFeedback = useCallback(
    async (eventId: string, outcome: EventOutcome) => {
      setBusyNudgeId(eventId);
      try {
        await submitEventFeedback(eventId, outcome);
      } catch {
        // Still dismiss toast locally so user is never stuck.
      } finally {
        setBusyNudgeId((current) => (current === eventId ? null : current));
        setActiveNudges((prev) => prev.filter((item) => item.event_id !== eventId));
      }
    },
    [],
  );

  const handleReplyToNudge = useCallback(
    (nudge: CompanionNudgePayload) => {
      void handleNudgeFeedback(nudge.event_id, "engaged");
      if (chat.quickChatThreadId) {
        void chat.selectThread(chat.quickChatThreadId);
      }
      if (activeView === "dashboard") {
        setDashboardChatMode("drawer");
      } else {
        selectView("chat");
      }
    },
    [activeView, chat, handleNudgeFeedback, selectView],
  );

  const handleUpdatePreferences = useCallback(async (input: UpdatePreferencesInput) => {
    const updated = await updatePreferences(input);
    setPreferences(updated);
  }, []);

  const handleToggleBrowserNotifications = useCallback(async () => {
    setBrowserNotificationStatus(null);
    if (browserNotificationsEnabled) {
      setBrowserNotificationsEnabled(false);
      window.localStorage.setItem(BROWSER_NOTIFICATIONS_KEY, "0");
      return;
    }
    if (typeof window === "undefined" || !("Notification" in window)) {
      setBrowserNotificationStatus("This browser does not support desktop notifications.");
      return;
    }
    let permission = window.Notification.permission;
    if (permission === "default") {
      permission = await window.Notification.requestPermission();
    }
    if (permission === "granted") {
      setBrowserNotificationsEnabled(true);
      window.localStorage.setItem(BROWSER_NOTIFICATIONS_KEY, "1");
    } else {
      setBrowserNotificationStatus("Notification permission was denied in your browser.");
    }
  }, [browserNotificationsEnabled]);

  const handleRunTestCheckIn = useCallback(async (): Promise<string> => {
    const result = await runHeartbeatCheck(true);
    if (result.status === "nudged" && result.event) {
      const payload = result.event.payload;
      const message = typeof payload.message === "string" ? payload.message : "";
      if (message) {
        pushNudge({
          event_id: result.event.id,
          topic: result.event.topic,
          tier: result.event.tier ?? "gentle",
          message,
          mood: "alert",
          card_id: typeof payload.card_id === "string" ? payload.card_id : null,
          card_title: typeof payload.card_title === "string" ? payload.card_title : null,
          trigger_id: typeof payload.trigger_id === "string" ? payload.trigger_id : null,
          trigger_label: typeof payload.trigger_label === "string" ? payload.trigger_label : null,
          companion_id:
            typeof payload.companion_id === "string" ? payload.companion_id : (manifest?.id ?? "nebi"),
          companion_name:
            typeof payload.companion_name === "string"
              ? payload.companion_name
              : (manifest?.name ?? "Nebi"),
          created_at: result.event.created_at,
        });
      }
      return "Sent a check-in notification.";
    }
    return "No check-in needed right now.";
  }, [manifest?.id, manifest?.name, pushNudge]);

  if (authChecking) {
    return (
      <div className="min-h-full bg-canvas text-ink-secondary flex items-center justify-center text-[13px]">
        Loading workspace...
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onAuthenticated={setUser} />;
  }

  const effectiveMinutes = previewMinutes ?? liveMinutes;
  const skyPhase = getSkyPhase(effectiveMinutes);
  const skyVisual = getSkyPhaseVisual(skyPhase);
  const activeSpace = spaces.find((space) => space.id === activeSpaceId) ?? spaces[0] ?? null;

  async function handleCreateSpace(name: string) {
    const created = await createSpace(name);
    setSpaces((prev) => [...prev, created]);
    setActiveSpaceId(created.id);
  }

  async function handleRenameSpace(spaceId: string, name: string) {
    const updated = await renameSpace(spaceId, name);
    setSpaces((prev) => prev.map((space) => (space.id === spaceId ? updated : space)));
  }

  async function handleDeleteSpace(spaceId: string) {
    await deleteSpace(spaceId);
    setSpaces((prev) => {
      const remaining = prev.filter((space) => space.id !== spaceId);
      if (activeSpaceId === spaceId) {
        setActiveSpaceId(remaining[0]?.id ?? null);
      }
      return remaining;
    });
  }

  async function handleAddCard(item: {
    widgetId: string;
    extensionId?: string | null;
    w: number;
    h: number;
  }) {
    if (!activeSpace) {
      return;
    }
    const pos = findNextCardPosition(cards, item.w, item.h);
    const created = await createCard(activeSpace.id, {
      widget_id: item.widgetId,
      extension_id: item.extensionId ?? null,
      x: pos.x,
      y: pos.y,
      w: item.w,
      h: item.h,
    });
    setCards((prev) => [...prev, created]);
    setCatalogOpen(false);
  }

  async function handleUpdateCardConfig(cardId: string, config: CardConfig) {
    const updated = await updateCard(cardId, { config });
    setCards((prev) => prev.map((card) => (card.id === cardId ? updated : card)));
  }

  async function handleDeleteCard(cardId: string) {
    await deleteCard(cardId);
    setCards((prev) => prev.filter((card) => card.id !== cardId));
  }

  async function handleSaveLayout(items: CardLayoutItem[]) {
    if (!activeSpace) {
      return;
    }
    const updated = await saveSpaceLayout(activeSpace.id, items);
    setCards(updated);
  }

  async function handleSaveMemory(category: string, contentMd: string) {
    const saved = await saveMemory(category, contentMd);
    setMemories((prev) => {
      const exists = prev.some((m) => m.category === saved.category);
      if (exists) {
        return prev.map((m) => (m.category === saved.category ? saved : m));
      }
      return [...prev, saved];
    });
  }

  async function handleLogout() {
    await logoutUser();
    setUser(null);
    setCustomizeMode(false);
    setCatalogOpen(false);
    setSettingsOpen(false);
    setDashboardChatMode("closed");
    selectView("dashboard");
  }

  const companionDisplayName = manifest?.name ?? catStatus.companionName;

  return (
    <div
      className="h-screen overflow-hidden flex flex-col bg-canvas text-ink-primary relative"
      style={
        activeView === "dashboard"
          ? {
              backgroundImage: `linear-gradient(180deg, ${skyVisual.ambientWash} 0%, transparent 260px)`,
            }
          : undefined
      }
    >
      <TopBar
        user={user}
        companionName={companionDisplayName}
        activeView={activeView}
        onSelectView={selectView}
        spaces={spaces}
        activeSpaceId={activeSpace?.id ?? null}
        onSelectSpace={setActiveSpaceId}
        onCreateSpace={handleCreateSpace}
        onRenameSpace={handleRenameSpace}
        onDeleteSpace={handleDeleteSpace}
        minutesOfDay={effectiveMinutes}
        isPreviewTime={previewMinutes !== null}
        customizeMode={customizeMode}
        onToggleCustomize={() => setCustomizeMode((prev) => !prev)}
        hasSyncableExtensions={extensions.some((ext) => ext.state.enabled)}
        syncingExtensions={syncingAllExtensions}
        onSyncAllExtensions={() => void handleSyncAllExtensions()}
        onOpenCatalog={() => setCatalogOpen(true)}
        onOpenSettings={() => setSettingsOpen(true)}
        onLogout={() => void handleLogout()}
      />

      {activeView === "dashboard" ? (
        <>
          <LivingSkyline
            minutesOfDay={effectiveMinutes}
            compact={skylineCompact}
            onToggleCompact={() => setSkylineCompact((prev) => !prev)}
            sillRef={sillRef}
          />

          <div className="flex-1 flex min-h-0 overflow-hidden">
            <main className="flex-1 flex flex-col min-w-0 min-h-0 overflow-y-auto">
              <DashboardGrid
                cards={cards}
                extensions={extensions}
                extensionRefreshVersion={extensionRefreshVersion}
                onExtensionSynced={refreshExtensions}
                onAskCompanion={handleAskCompanion}
                spaceName={activeSpace?.name ?? "Home"}
                customizeMode={customizeMode}
                memories={memories}
                triggersByCardId={triggersByCardId}
                onTriggersChanged={refreshTriggers}
                onOpenCatalog={() => setCatalogOpen(true)}
                onUpdateCardConfig={handleUpdateCardConfig}
                onDeleteCard={handleDeleteCard}
                onSaveLayout={handleSaveLayout}
                onSaveMemory={handleSaveMemory}
              />
            </main>

            {dashboardChatMode === "drawer" && (
              <DashboardChatDrawer
                manifest={manifest}
                displayName={user.display_name}
                messages={chat.quickChatMessages}
                quickChatThreadId={chat.quickChatThreadId}
                streaming={chat.streaming}
                busyActionIds={chat.busyActionIds}
                onSend={handleSendQuickChat}
                onStopStreaming={chat.stopStreaming}
                onConfirmAction={chat.confirmAction}
                onCancelAction={chat.cancelAction}
                onUndoAction={chat.undoAction}
                onSwitchToBubble={() => setDashboardChatMode("bubble")}
                onOpenFullChat={handleOpenFullChat}
                onClose={() => setDashboardChatMode("closed")}
              />
            )}
          </div>

          <CompanionOverlay
            manifest={manifest}
            sillRef={sillRef}
            skylineCompact={skylineCompact}
            cardsKey={`${cards.map((c) => `${c.id}:${c.x},${c.y},${c.w},${c.h}`).join("|")}|drawer:${dashboardChatMode === "drawer" ? 1 : 0}`}
            skyPhase={skyPhase}
            lampOn={skyVisual.lampOn}
            displayName={user.display_name}
            messages={chat.quickChatMessages}
            sendingChat={chat.streaming.active && chat.streaming.threadId === chat.quickChatThreadId}
            streaming={chat.streaming}
            quickChatThreadId={chat.quickChatThreadId}
            busyActionIds={chat.busyActionIds}
            suggestFullChat={chat.suggestFullChat}
            onDismissSuggestFullChat={chat.dismissSuggestFullChat}
            onOpenFullChat={handleOpenFullChat}
            onStopStreaming={chat.stopStreaming}
            onConfirmAction={chat.confirmAction}
            onCancelAction={chat.cancelAction}
            onUndoAction={chat.undoAction}
            liveMood={chat.liveMood}
            onSendChat={handleSendQuickChat}
            requestedPerch={requestedPerch}
            onStatusChange={handleCatStatusChange}
            chatOpen={dashboardChatMode === "bubble"}
            onToggleChat={() =>
              setDashboardChatMode((prev) => (prev === "closed" ? "bubble" : "closed"))
            }
            onCloseChat={() => setDashboardChatMode("closed")}
            onDockToDrawer={handleDockToDrawer}
            rightInsetPx={dashboardChatMode === "drawer" ? 400 : 0}
          />

          <CardCatalogDrawer
            open={catalogOpen}
            activeSpaceName={activeSpace?.name ?? "Home"}
            extensions={extensions}
            oauthNotice={oauthNotice}
            onDismissOAuthNotice={() => setOAuthNotice(null)}
            syncingAllExtensions={syncingAllExtensions}
            onSyncAllExtensions={handleSyncAllExtensions}
            onExtensionsChanged={refreshExtensions}
            onClose={() => setCatalogOpen(false)}
            onAddCard={handleAddCard}
          />
        </>
      ) : (
        <ChatPage
          manifest={manifest}
          displayName={user.display_name}
          minutesOfDay={effectiveMinutes}
          lampOn={skyVisual.lampOn}
          threads={chat.threads}
          activeThreadId={chat.activeThreadId}
          messages={chat.activeThreadMessages}
          loadingMessages={
            chat.loadingThreadId !== null && chat.loadingThreadId === chat.activeThreadId
          }
          streaming={chat.streaming}
          liveMood={chat.liveMood}
          busyActionIds={chat.busyActionIds}
          onSelectThread={(threadId) => void chat.selectThread(threadId)}
          onCreateThread={handleCreateTalk}
          onRenameThread={chat.renameThreadById}
          onDeleteThread={chat.deleteThreadById}
          onSendMessage={chat.sendMessage}
          onStopStreaming={chat.stopStreaming}
          onConfirmAction={chat.confirmAction}
          onCancelAction={chat.cancelAction}
          onUndoAction={chat.undoAction}
        />
      )}

      {activeNudges[0] && (
        <NudgeToast
          nudge={activeNudges[0]}
          manifest={manifest}
          busy={busyNudgeId === activeNudges[0].event_id}
          onReply={handleReplyToNudge}
          onFeedback={(eventId, outcome) => void handleNudgeFeedback(eventId, outcome)}
        />
      )}

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        liveMinutes={liveMinutes}
        previewMinutes={previewMinutes}
        onChangePreviewMinutes={setPreviewMinutes}
        skylineCompact={skylineCompact}
        onToggleSkylineCompact={() => setSkylineCompact((prev) => !prev)}
        companionName={companionDisplayName}
        currentPerchLabel={catStatus.perchLabel}
        currentCatState={catStatus.state}
        onCallCatToPerch={(spot) =>
          setRequestedPerch((prev) => ({ spot, seq: (prev?.seq ?? 0) + 1 }))
        }
        preferences={preferences}
        onUpdatePreferences={handleUpdatePreferences}
        browserNotificationsEnabled={browserNotificationsEnabled}
        browserNotificationStatus={browserNotificationStatus}
        onToggleBrowserNotifications={handleToggleBrowserNotifications}
        onRunTestCheckIn={handleRunTestCheckIn}
      />
    </div>
  );
}
