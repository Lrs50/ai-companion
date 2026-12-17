import { useEffect, useRef, useState } from "react";
import GridLayout, { type Layout } from "react-grid-layout";
import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";
import { Plus } from "lucide-react";
import type {
  CardConfig,
  CardLayoutItem,
  CardTrigger,
  DashboardCard,
  ExtensionCatalogItem,
  UserMemory,
} from "../../api";
import { PixelIcon } from "../../sdk";
import { CoreCard } from "./CoreCardContent";
import { ExtensionCard } from "./ExtensionCardContent";

interface DashboardGridProps {
  cards: DashboardCard[];
  extensions: ExtensionCatalogItem[];
  extensionRefreshVersion: number;
  extensionRefreshVersions: Record<string, number>;
  onExtensionSynced: () => Promise<void>;
  onAskCompanion?: (prompt: string) => void;
  spaceName: string;
  customizeMode: boolean;
  memories: UserMemory[];
  triggersByCardId: Record<string, CardTrigger[]>;
  onTriggersChanged: () => Promise<void>;
  onOpenCatalog: () => void;
  onUpdateCardConfig: (cardId: string, config: CardConfig) => Promise<void>;
  onDeleteCard: (cardId: string) => Promise<void>;
  onSaveLayout: (items: CardLayoutItem[]) => Promise<void>;
  onSaveMemory: (category: string, contentMd: string) => Promise<void>;
}

export function DashboardGrid({
  cards,
  extensions,
  extensionRefreshVersion,
  extensionRefreshVersions,
  onExtensionSynced,
  onAskCompanion,
  spaceName,
  customizeMode,
  memories,
  triggersByCardId,
  onTriggersChanged,
  onOpenCatalog,
  onUpdateCardConfig,
  onDeleteCard,
  onSaveLayout,
  onSaveMemory,
}: DashboardGridProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [gridWidth, setGridWidth] = useState(1200);

  useEffect(() => {
    const node = containerRef.current;
    if (!node) {
      return;
    }
    const updateWidth = () => {
      const next = Math.max(320, Math.floor(node.clientWidth));
      setGridWidth(next);
    };
    updateWidth();
    const observer = new ResizeObserver(updateWidth);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  if (cards.length === 0) {
    return (
      <div
        ref={containerRef}
        className="flex-1 w-full dot-grid-canvas flex items-center justify-center p-6"
        style={{ zIndex: "var(--z-grid)" }}
      >
        <div className="w-full max-w-[360px] rounded-[6px] border border-dashed border-border-strong bg-surface/80 p-6 flex flex-col items-center text-center gap-3">
          <PixelIcon src="/assets/icons/add_card.png" size={32} />
          <div className="space-y-1">
            <h2 className="text-[14px] font-semibold tracking-[-0.01em] text-ink-primary">
              No cards in {spaceName}
            </h2>
            <p className="text-[12px] text-ink-secondary">
              Add a card to start setting up this tab.
            </p>
          </div>
          <button
            type="button"
            onClick={onOpenCatalog}
            className="h-8 px-3 rounded-[4px] bg-accent text-ink-on-accent font-semibold text-[12px] hover:bg-accent-hover active:scale-[0.98] inline-flex items-center gap-1.5 transition-all cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add your first card</span>
          </button>
        </div>
      </div>
    );
  }

  const layout: Layout[] = cards.map((card) => ({
    i: card.id,
    x: card.x,
    y: card.y,
    w: card.w,
    h: card.h,
    minW: 2,
    minH: 2,
    maxW: 12,
  }));

  function handleCommitLayout(nextLayout: Layout[]) {
    if (!customizeMode) {
      return;
    }
    const payload: CardLayoutItem[] = nextLayout.map((item) => ({
      id: item.i,
      x: item.x,
      y: item.y,
      w: item.w,
      h: item.h,
    }));
    void onSaveLayout(payload);
  }

  return (
    <div
      ref={containerRef}
      className={`flex-1 w-full p-[12px] ${customizeMode ? "dot-grid-canvas" : ""}`}
      style={{ zIndex: "var(--z-grid)" }}
    >
      <GridLayout
        className="layout"
        layout={layout}
        cols={12}
        rowHeight={68}
        width={gridWidth - 24}
        margin={[10, 10]}
        containerPadding={[0, 0]}
        isDraggable={customizeMode}
        isResizable={customizeMode}
        draggableHandle=".widget-drag-handle"
        onDragStop={handleCommitLayout}
        onResizeStop={handleCommitLayout}
      >
        {cards.map((card) => (
          <div key={card.id} data-card-id={card.id}>
            {card.extension_id ? (
              <ExtensionCard
                card={card}
                extension={
                  extensions.find((ext) => ext.manifest.id === card.extension_id) ?? null
                }
                customizeMode={customizeMode}
                refreshVersion={
                  extensionRefreshVersion + (extensionRefreshVersions[card.extension_id] ?? 0)
                }
                onExtensionSynced={onExtensionSynced}
                onAskCompanion={onAskCompanion}
                onUpdateConfig={onUpdateCardConfig}
                onDeleteCard={onDeleteCard}
              />
            ) : (
              <CoreCard
                card={card}
                customizeMode={customizeMode}
                onUpdateConfig={onUpdateCardConfig}
                onDeleteCard={onDeleteCard}
                memories={memories}
                onSaveMemory={onSaveMemory}
                triggers={triggersByCardId[card.id] ?? []}
                onTriggersChanged={onTriggersChanged}
              />
            )}
          </div>
        ))}
      </GridLayout>
    </div>
  );
}
