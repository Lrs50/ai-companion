import { useCallback, useEffect, useRef, useState } from "react";
import {
  type CardConfig,
  type CardLayoutItem,
  type ChatMessage,
  type CoreWidgetId,
  createCard,
  createSpace,
  type DashboardCard,
  type DashboardSpace,
  deleteCard,
  deleteSpace,
  fetchCards,
  fetchChatMessages,
  fetchMe,
  fetchMemories,
  fetchSpaces,
  logoutUser,
  renameSpace,
  saveMemory,
  saveSpaceLayout,
  sendChatMessage,
  updateCard,
  type User,
  type UserMemory,
} from "./api/client";
import { AuthScreen } from "./features/auth/AuthScreen";
import { CompanionOverlay } from "./features/companion/CompanionOverlay";
import type { CompanionStateName } from "./features/companion/types";
import { CardCatalogDrawer } from "./features/dashboard/CardCatalogDrawer";
import { DashboardGrid } from "./features/dashboard/DashboardGrid";
import { SettingsModal } from "./features/dashboard/SettingsModal";
import { TopBar } from "./features/dashboard/TopBar";
import { getSkyPhase, getSkyPhaseVisual } from "./features/skyline/celestial";
import { LivingSkyline } from "./features/skyline/LivingSkyline";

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

  const [spaces, setSpaces] = useState<DashboardSpace[]>([]);
  const [activeSpaceId, setActiveSpaceId] = useState<string | null>(null);
  const [cards, setCards] = useState<DashboardCard[]>([]);
  const [memories, setMemories] = useState<UserMemory[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sendingChat, setSendingChat] = useState(false);

  const [customizeMode, setCustomizeMode] = useState(false);
  const [catalogOpen, setCatalogOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [skylineCompact, setSkylineCompact] = useState(false);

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
    const [loadedSpaces, loadedMemories, loadedMessages] = await Promise.all([
      fetchSpaces(),
      fetchMemories(),
      fetchChatMessages(),
    ]);
    setSpaces(loadedSpaces);
    setMemories(loadedMemories);
    setMessages(loadedMessages);
    setActiveSpaceId((prev) => {
      if (prev && loadedSpaces.some((space) => space.id === prev)) {
        return prev;
      }
      return loadedSpaces[0]?.id ?? null;
    });
  }, []);

  useEffect(() => {
    if (!user) {
      setSpaces([]);
      setActiveSpaceId(null);
      setCards([]);
      setMemories([]);
      setMessages([]);
      return;
    }
    void loadWorkspaceData();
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

  async function handleAddCard(item: { widgetId: CoreWidgetId; w: number; h: number }) {
    if (!activeSpace) {
      return;
    }
    const pos = findNextCardPosition(cards, item.w, item.h);
    const created = await createCard(activeSpace.id, {
      widget_id: item.widgetId,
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

  async function handleSendChat(content: string) {
    setSendingChat(true);
    try {
      const turn = await sendChatMessage(content);
      setMessages((prev) => [...prev, turn.user_message, turn.assistant_message]);
    } finally {
      setSendingChat(false);
    }
  }

  async function handleLogout() {
    await logoutUser();
    setUser(null);
    setCustomizeMode(false);
    setCatalogOpen(false);
    setSettingsOpen(false);
  }

  return (
    <div
      className="min-h-full flex flex-col bg-canvas text-ink-primary relative"
      style={{
        backgroundImage: `linear-gradient(180deg, ${skyVisual.ambientWash} 0%, transparent 260px)`,
      }}
    >
      <TopBar
        user={user}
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
        onOpenCatalog={() => setCatalogOpen(true)}
        onOpenSettings={() => setSettingsOpen(true)}
        onLogout={() => void handleLogout()}
      />

      <LivingSkyline
        minutesOfDay={effectiveMinutes}
        compact={skylineCompact}
        onToggleCompact={() => setSkylineCompact((prev) => !prev)}
        sillRef={sillRef}
      />

      <main className="flex-1 flex flex-col min-h-0">
        <DashboardGrid
          cards={cards}
          spaceName={activeSpace?.name ?? "Home"}
          customizeMode={customizeMode}
          memories={memories}
          onOpenCatalog={() => setCatalogOpen(true)}
          onUpdateCardConfig={handleUpdateCardConfig}
          onDeleteCard={handleDeleteCard}
          onSaveLayout={handleSaveLayout}
          onSaveMemory={handleSaveMemory}
        />
      </main>

      <CompanionOverlay
        sillRef={sillRef}
        skylineCompact={skylineCompact}
        cardsKey={cards.map((c) => `${c.id}:${c.x},${c.y},${c.w},${c.h}`).join("|")}
        skyPhase={skyPhase}
        lampOn={skyVisual.lampOn}
        displayName={user.display_name}
        messages={messages}
        sendingChat={sendingChat}
        onSendChat={handleSendChat}
        requestedPerch={requestedPerch}
        onStatusChange={handleCatStatusChange}
      />

      <CardCatalogDrawer
        open={catalogOpen}
        activeSpaceName={activeSpace?.name ?? "Home"}
        onClose={() => setCatalogOpen(false)}
        onAddCard={handleAddCard}
      />

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        liveMinutes={liveMinutes}
        previewMinutes={previewMinutes}
        onChangePreviewMinutes={setPreviewMinutes}
        skylineCompact={skylineCompact}
        onToggleSkylineCompact={() => setSkylineCompact((prev) => !prev)}
        companionName={catStatus.companionName}
        currentPerchLabel={catStatus.perchLabel}
        currentCatState={catStatus.state}
        onCallCatToPerch={(spot) =>
          setRequestedPerch((prev) => ({ spot, seq: (prev?.seq ?? 0) + 1 }))
        }
      />
    </div>
  );
}
