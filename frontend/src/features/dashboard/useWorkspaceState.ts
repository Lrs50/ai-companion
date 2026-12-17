import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  type CardConfig,
  type CardLayoutItem,
  type CardTrigger,
  createCard,
  createSpace,
  type DashboardCard,
  type DashboardSpace,
  deleteCard,
  deleteSpace,
  type ExtensionCatalogItem,
  fetchAllTriggers,
  fetchCards,
  fetchExtensions,
  fetchMemories,
  fetchSpaces,
  renameSpace,
  saveMemory,
  saveSpaceLayout,
  syncAllExtensions,
  updateCard,
  type UserMemory,
} from "../../api";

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

interface UseWorkspaceStateOptions {
  enabled: boolean;
  loadAllSpacesCards: boolean;
}

export function useWorkspaceState({
  enabled,
  loadAllSpacesCards,
}: UseWorkspaceStateOptions) {
  const [spaces, setSpaces] = useState<DashboardSpace[]>([]);
  const [activeSpaceId, setActiveSpaceId] = useState<string | null>(null);
  const [cards, setCards] = useState<DashboardCard[]>([]);
  const [cardsBySpaceId, setCardsBySpaceId] = useState<Record<string, DashboardCard[]>>({});
  const [memories, setMemories] = useState<UserMemory[]>([]);
  const [triggers, setTriggers] = useState<CardTrigger[]>([]);
  const [extensions, setExtensions] = useState<ExtensionCatalogItem[]>([]);
  const [extensionRefreshVersion, setExtensionRefreshVersion] = useState(0);
  const [extensionRefreshVersions, setExtensionRefreshVersions] = useState<Record<string, number>>(
    {},
  );
  const [syncingAllExtensions, setSyncingAllExtensions] = useState(false);

  const activeSpaceIdRef = useRef<string | null>(activeSpaceId);
  activeSpaceIdRef.current = activeSpaceId;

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

  const bumpExtensionRefresh = useCallback((extensionId?: string) => {
    if (extensionId) {
      setExtensionRefreshVersions((prev) => ({
        ...prev,
        [extensionId]: (prev[extensionId] ?? 0) + 1,
      }));
    } else {
      setExtensionRefreshVersion((prev) => prev + 1);
    }
    void fetchExtensions()
      .then((loaded) => setExtensions(loaded))
      .catch(() => undefined);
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
    if (!enabled) {
      setSpaces([]);
      setActiveSpaceId(null);
      setCards([]);
      setCardsBySpaceId({});
      setMemories([]);
      setTriggers([]);
      setExtensions([]);
      return;
    }
    void loadWorkspaceData();
  }, [enabled, loadWorkspaceData]);

  useEffect(() => {
    if (!enabled || typeof document === "undefined") {
      return;
    }
    let hiddenAt: number | null = null;
    const handleVisibility = () => {
      if (document.visibilityState === "hidden") {
        hiddenAt = Date.now();
        return;
      }
      if (hiddenAt !== null && Date.now() - hiddenAt >= 30_000) {
        setExtensionRefreshVersion((prev) => prev + 1);
        void fetchExtensions()
          .then((loaded) => setExtensions(loaded))
          .catch(() => undefined);
      }
      hiddenAt = null;
    };
    document.addEventListener("visibilitychange", handleVisibility);
    return () => document.removeEventListener("visibilitychange", handleVisibility);
  }, [enabled]);

  useEffect(() => {
    if (!enabled || !activeSpaceId) {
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
  }, [enabled, activeSpaceId]);

  useEffect(() => {
    if (!enabled || !loadAllSpacesCards || spaces.length === 0) {
      return;
    }
    let cancelled = false;
    Promise.all(
      spaces.map(async (space) => [space.id, await fetchCards(space.id)] as const),
    )
      .then((entries) => {
        if (!cancelled) {
          setCardsBySpaceId(Object.fromEntries(entries));
        }
      })
      .catch(() => {
        // Keep previously cached placement map if fetch fails.
      });
    return () => {
      cancelled = true;
    };
  }, [enabled, loadAllSpacesCards, spaces]);

  const activeSpace = useMemo(
    () => spaces.find((space) => space.id === activeSpaceId) ?? spaces[0] ?? null,
    [activeSpaceId, spaces],
  );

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

  const placedSpacesByWidgetId = useMemo(() => {
    const map: Record<string, string[]> = {};
    for (const space of spaces) {
      const spaceCards = space.id === activeSpaceId ? cards : (cardsBySpaceId[space.id] ?? []);
      for (const card of spaceCards) {
        const list = map[card.widget_id] ?? [];
        if (!list.includes(space.name)) {
          list.push(space.name);
        }
        map[card.widget_id] = list;
      }
    }
    return map;
  }, [activeSpaceId, cards, cardsBySpaceId, spaces]);

  const handleCreateSpace = useCallback(async (name: string) => {
    const created = await createSpace(name);
    setSpaces((prev) => [...prev, created]);
    setActiveSpaceId(created.id);
  }, []);

  const handleRenameSpace = useCallback(async (spaceId: string, name: string) => {
    const updated = await renameSpace(spaceId, name);
    setSpaces((prev) => prev.map((space) => (space.id === spaceId ? updated : space)));
  }, []);

  const handleDeleteSpace = useCallback(
    async (spaceId: string) => {
      await deleteSpace(spaceId);
      setSpaces((prev) => {
        const remaining = prev.filter((space) => space.id !== spaceId);
        if (activeSpaceId === spaceId) {
          setActiveSpaceId(remaining[0]?.id ?? null);
        }
        return remaining;
      });
    },
    [activeSpaceId],
  );

  const handleAddWidgetToSpace = useCallback(
    async (
      spaceId: string,
      item: {
        widgetId: string;
        extensionId?: string | null;
        w: number;
        h: number;
      },
    ) => {
      const existing =
        spaceId === activeSpaceId
          ? cards
          : (cardsBySpaceId[spaceId] ?? (await fetchCards(spaceId)));
      const pos = findNextCardPosition(existing, item.w, item.h);
      const created = await createCard(spaceId, {
        widget_id: item.widgetId,
        extension_id: item.extensionId ?? null,
        x: pos.x,
        y: pos.y,
        w: item.w,
        h: item.h,
      });
      setCardsBySpaceId((prev) => ({
        ...prev,
        [spaceId]: [...(prev[spaceId] ?? existing), created],
      }));
      if (spaceId === activeSpaceId) {
        setCards((prev) => [...prev, created]);
      }
    },
    [activeSpaceId, cards, cardsBySpaceId],
  );

  const handleUpdateCardConfig = useCallback(async (cardId: string, config: CardConfig) => {
    const updated = await updateCard(cardId, { config });
    setCards((prev) => prev.map((card) => (card.id === cardId ? updated : card)));
  }, []);

  const handleDeleteCard = useCallback(async (cardId: string) => {
    await deleteCard(cardId);
    setCards((prev) => prev.filter((card) => card.id !== cardId));
  }, []);

  const handleSaveLayout = useCallback(
    async (items: CardLayoutItem[]) => {
      if (!activeSpace) {
        return;
      }
      const updated = await saveSpaceLayout(activeSpace.id, items);
      setCards(updated);
    },
    [activeSpace],
  );

  const handleSaveMemory = useCallback(async (category: string, contentMd: string) => {
    const saved = await saveMemory(category, contentMd);
    setMemories((prev) => {
      const exists = prev.some((m) => m.category === saved.category);
      if (exists) {
        return prev.map((m) => (m.category === saved.category ? saved : m));
      }
      return [...prev, saved];
    });
  }, []);

  return {
    spaces,
    activeSpace,
    activeSpaceId,
    setActiveSpaceId,
    cards,
    memories,
    triggersByCardId,
    extensions,
    extensionRefreshVersion,
    extensionRefreshVersions,
    syncingAllExtensions,
    placedSpacesByWidgetId,
    loadWorkspaceData,
    refreshTriggers,
    refreshExtensions,
    bumpExtensionRefresh,
    handleSyncAllExtensions,
    handleCreateSpace,
    handleRenameSpace,
    handleDeleteSpace,
    handleAddWidgetToSpace,
    handleUpdateCardConfig,
    handleDeleteCard,
    handleSaveLayout,
    handleSaveMemory,
  };
}
