import { useCallback, useEffect, useRef, useState } from "react";
import {
  type CompanionNudgePayload,
  type EventOutcome,
  fetchCompanionManifest,
  fetchMe,
  fetchPreferences,
  logoutUser,
  runHeartbeatCheck,
  type SendChatOptions,
  submitEventFeedback,
  updatePreferences,
  type UpdatePreferencesInput,
  type User,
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
import { useWorkspaceState } from "./features/dashboard/useWorkspaceState";
import { ExtensionsPage } from "./features/extensions/ExtensionsPage";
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

type AppView = "dashboard" | "chat" | "extensions";
type DashboardChatMode = "closed" | "bubble" | "drawer";

function getInitialView(): AppView {
  if (typeof window !== "undefined") {
    if (window.location.hash === "#chat") {
      return "chat";
    }
    if (window.location.hash === "#extensions") {
      return "extensions";
    }
  }
  return "dashboard";
}

function getCurrentMinutesOfDay(): number {
  const now = new Date();
  return now.getHours() * 60 + now.getMinutes();
}

export function App() {
  const [authChecking, setAuthChecking] = useState(true);
  const [user, setUser] = useState<User | null>(null);
  const [activeView, setActiveView] = useState<AppView>(getInitialView);

  const [manifest, setManifest] = useState<CompanionManifest | null>(null);
  const [preferences, setPreferences] = useState<UserPreferences | null>(null);
  const [selectedExtensionId, setSelectedExtensionId] = useState<string | null>(null);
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
  }>({ companionName: "Companion", perchLabel: "Window sill", state: "idle" });

  const sillRef = useRef<HTMLDivElement | null>(null);

  const workspace = useWorkspaceState({
    enabled: Boolean(user),
    loadAllSpacesCards: activeView === "extensions",
  });
  const { refreshExtensions, loadWorkspaceData } = workspace;

  const selectView = useCallback((view: AppView) => {
    setActiveView(view);
    if (typeof window !== "undefined") {
      const targetHash =
        view === "chat" ? "#chat" : view === "extensions" ? "#extensions" : "#dashboard";
      if (window.location.hash !== targetHash) {
        window.history.replaceState(null, "", targetHash);
      }
    }
  }, []);

  const openExtensions = useCallback(
    (extensionId?: string) => {
      setCatalogOpen(false);
      if (extensionId) {
        setSelectedExtensionId(extensionId);
      }
      selectView("extensions");
    },
    [selectView],
  );

  useEffect(() => {
    function handleHashChange() {
      if (window.location.hash === "#chat") {
        setActiveView("chat");
      } else if (window.location.hash === "#extensions") {
        setActiveView("extensions");
      } else {
        setActiveView("dashboard");
      }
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
    if (extId) {
      setSelectedExtensionId(extId);
    }
    selectView("extensions");
    void refreshExtensions();
    const cleanUrl = `${window.location.pathname}#extensions`;
    window.history.replaceState(null, "", cleanUrl);
  }, [refreshExtensions, selectView, user]);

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
    onExtensionUpdated: workspace.bumpExtensionRefresh,
    onCompanionSignal: handleCompanionSignal,
    onCompanionNudge: pushNudge,
  });

  useEffect(() => {
    if (!user) {
      setActiveNudges([]);
      setPreferences(null);
      setManifest(null);
      return;
    }

    let active = true;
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
  }, [user]);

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
      const targetThreadId = chat.quickChatThreadId ?? (await chat.createNewThread()).id;
      await chat.sendMessage(targetThreadId, content, {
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

  const handleAskCompanionFromExtensions = useCallback(
    (prompt: string) => {
      const trimmed = prompt.trim();
      if (!trimmed) {
        return;
      }
      if (chat.quickChatThreadId) {
        void chat.selectThread(chat.quickChatThreadId);
      }
      selectView("chat");
      void handleSendQuickChat(trimmed, { surface: "chat_page" });
    },
    [chat, handleSendQuickChat, selectView],
  );

  const handleCreateTalk = useCallback(async () => {
    await chat.createNewThread();
  }, [chat]);

  const handleNewQuickChat = useCallback(async () => {
    await chat.startNewQuickChat();
  }, [chat]);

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
            typeof payload.companion_id === "string" ? payload.companion_id : (manifest?.id ?? "default"),
          companion_name:
            typeof payload.companion_name === "string"
              ? payload.companion_name
              : (manifest?.name ?? "Companion"),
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
  const companionDisplayName = manifest?.name ?? catStatus.companionName;

  async function handleAddCard(item: {
    widgetId: string;
    extensionId?: string | null;
    w: number;
    h: number;
  }) {
    if (!workspace.activeSpace) {
      return;
    }
    await workspace.handleAddWidgetToSpace(workspace.activeSpace.id, item);
    setCatalogOpen(false);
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
        spaces={workspace.spaces}
        activeSpaceId={workspace.activeSpace?.id ?? null}
        onSelectSpace={workspace.setActiveSpaceId}
        onCreateSpace={workspace.handleCreateSpace}
        onRenameSpace={workspace.handleRenameSpace}
        onDeleteSpace={workspace.handleDeleteSpace}
        minutesOfDay={effectiveMinutes}
        isPreviewTime={previewMinutes !== null}
        customizeMode={customizeMode}
        onToggleCustomize={() => setCustomizeMode((prev) => !prev)}
        hasSyncableExtensions={workspace.extensions.some((ext) => ext.state.enabled)}
        syncingExtensions={workspace.syncingAllExtensions}
        onSyncAllExtensions={() => void workspace.handleSyncAllExtensions()}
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
                cards={workspace.cards}
                extensions={workspace.extensions}
                extensionRefreshVersion={workspace.extensionRefreshVersion}
                extensionRefreshVersions={workspace.extensionRefreshVersions}
                onExtensionSynced={workspace.refreshExtensions}
                onAskCompanion={handleAskCompanion}
                spaceName={workspace.activeSpace?.name ?? "Home"}
                customizeMode={customizeMode}
                memories={workspace.memories}
                triggersByCardId={workspace.triggersByCardId}
                onTriggersChanged={workspace.refreshTriggers}
                onOpenCatalog={() => setCatalogOpen(true)}
                onUpdateCardConfig={workspace.handleUpdateCardConfig}
                onDeleteCard={workspace.handleDeleteCard}
                onSaveLayout={workspace.handleSaveLayout}
                onSaveMemory={workspace.handleSaveMemory}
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
                onNewConversation={handleNewQuickChat}
                onClose={() => setDashboardChatMode("closed")}
              />
            )}
          </div>

          <CompanionOverlay
            manifest={manifest}
            sillRef={sillRef}
            skylineCompact={skylineCompact}
            cardsKey={`${workspace.cards.map((c) => `${c.id}:${c.x},${c.y},${c.w},${c.h}`).join("|")}|drawer:${dashboardChatMode === "drawer" ? 1 : 0}`}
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
            onNewConversation={handleNewQuickChat}
            rightInsetPx={dashboardChatMode === "drawer" ? 400 : 0}
          />

          <CardCatalogDrawer
            open={catalogOpen}
            activeSpaceName={workspace.activeSpace?.name ?? "Home"}
            extensions={workspace.extensions}
            onClose={() => setCatalogOpen(false)}
            onManageExtensions={openExtensions}
            onAddCard={handleAddCard}
          />
        </>
      ) : activeView === "extensions" ? (
        <ExtensionsPage
          extensions={workspace.extensions}
          companionName={companionDisplayName}
          spaces={workspace.spaces}
          activeSpaceId={workspace.activeSpace?.id ?? null}
          placedSpacesByWidgetId={workspace.placedSpacesByWidgetId}
          selectedExtensionId={selectedExtensionId}
          onSelectExtension={setSelectedExtensionId}
          oauthNotice={oauthNotice}
          onDismissOAuthNotice={() => setOAuthNotice(null)}
          onExtensionsChanged={workspace.refreshExtensions}
          onAddWidgetToSpace={workspace.handleAddWidgetToSpace}
          onAskCompanion={handleAskCompanionFromExtensions}
        />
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
