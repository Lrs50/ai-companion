import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import {
  fetchExtensionWidgetData,
  runExtensionWidgetAction,
  syncExtension,
  type CardConfig,
  type DashboardCard,
  type ExtensionCatalogItem,
  type WidgetDataResponse,
} from "../../api";
import {
  BreakdownRenderer,
  ChartRenderer,
  KpiRenderer,
  ListRenderer,
  WidgetShell,
  getCustomWidgetComponent,
  type BreakdownWidgetPayload,
  type ChartWidgetPayload,
  type KpiWidgetPayload,
  type ListWidgetPayload,
  type WidgetStatus,
} from "../../sdk";

interface ExtensionCardProps {
  card: DashboardCard;
  extension: ExtensionCatalogItem | null;
  customizeMode: boolean;
  refreshVersion: number;
  onExtensionSynced?: () => Promise<void>;
  onAskCompanion?: (prompt: string) => void;
  onUpdateConfig: (cardId: string, config: CardConfig) => Promise<void>;
  onDeleteCard: (cardId: string) => Promise<void>;
}

function formatSyncMeta(iso: string | null): string | undefined {
  if (!iso) {
    return undefined;
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return undefined;
  }
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function ExtensionCard({
  card,
  extension,
  customizeMode,
  refreshVersion,
  onExtensionSynced,
  onAskCompanion,
  onUpdateConfig,
  onDeleteCard,
}: ExtensionCardProps) {
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [response, setResponse] = useState<WidgetDataResponse | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);

  const extensionId = card.extension_id ?? extension?.manifest.id ?? "";
  const widgetDecl = extension?.manifest.widgets.find((w) => w.id === card.widget_id) ?? null;
  const title = card.config.title || widgetDecl?.name || card.widget_id;
  const iconSrc =
    extension && extension.manifest.pixel_icon
      ? `${extension.asset_base_url}/${extension.manifest.pixel_icon.replace(/^assets\//, "")}`
      : "/assets/icons/add_card.png";

  const widgetConfigKey = JSON.stringify(card.config.widget_config ?? {});

  const loadData = useCallback(async () => {
    if (!extensionId) {
      setLoading(false);
      setFetchError("Extension is not installed.");
      return;
    }
    setLoading(true);
    setFetchError(null);
    try {
      const parsedConfig = JSON.parse(widgetConfigKey) as Record<string, unknown>;
      const next = await fetchExtensionWidgetData(extensionId, card.widget_id, parsedConfig);
      setResponse(next);
    } catch (err) {
      setFetchError(err instanceof Error ? err.message : "Unable to load widget data.");
    } finally {
      setLoading(false);
    }
  }, [card.widget_id, extensionId, widgetConfigKey]);

  useEffect(() => {
    void loadData();
  }, [loadData, refreshVersion]);

  const handleSyncAndReload = useCallback(async () => {
    if (!extensionId || syncing) {
      return;
    }
    setSyncing(true);
    setFetchError(null);
    try {
      await syncExtension(extensionId);
      if (onExtensionSynced) {
        await onExtensionSynced();
      } else {
        await loadData();
      }
    } catch (err) {
      setFetchError(err instanceof Error ? err.message : "Could not sync right now.");
    } finally {
      setSyncing(false);
    }
  }, [extensionId, loadData, onExtensionSynced, syncing]);

  const handleCallAction = useCallback(
    async (actionName: string, payload: Record<string, unknown>) => {
      const result = await runExtensionWidgetAction(extensionId, actionName, payload);
      return result.data;
    },
    [extensionId],
  );

  let status: WidgetStatus = "ready";
  if (loading && !response) {
    status = "loading";
  } else if (fetchError) {
    status = "error";
  } else if (response) {
    status = response.status;
  }

  const payload = response?.payload ?? null;
  const emptyMessage =
    payload && typeof payload.empty_message === "string" ? payload.empty_message : undefined;

  const configSchemaEntries = widgetDecl ? Object.entries(widgetDecl.config_schema) : [];
  const selectField = configSchemaEntries.find(([, spec]) => spec.type === "select");

  async function handleSelectChange(key: string, value: string) {
    const nextWidgetConfig = {
      ...(card.config.widget_config ?? {}),
      [key]: value,
    };
    await onUpdateConfig(card.id, {
      ...card.config,
      widget_config: nextWidgetConfig,
    });
  }

  function renderBody() {
    if (!response || !payload) {
      return null;
    }

    if (response.renderer === "kpi") {
      return <KpiRenderer data={payload as unknown as KpiWidgetPayload} />;
    }
    if (response.renderer === "chart") {
      return <ChartRenderer data={payload as unknown as ChartWidgetPayload} />;
    }
    if (response.renderer === "breakdown") {
      return <BreakdownRenderer data={payload as unknown as BreakdownWidgetPayload} />;
    }
    if (response.renderer === "list") {
      return <ListRenderer data={payload as unknown as ListWidgetPayload} />;
    }

    const CustomComponent = getCustomWidgetComponent(card.widget_id);
    if (!CustomComponent) {
      return (
        <div className="flex-1 flex items-center justify-center text-[12px] text-ink-muted text-center">
          Custom view for {card.widget_id} is not bundled yet.
        </div>
      );
    }

    return (
      <CustomComponent
        data={payload}
        config={card.config.widget_config ?? {}}
        callAction={handleCallAction}
        refresh={loadData}
        askCompanion={onAskCompanion}
      />
    );
  }

  return (
    <WidgetShell
      title={title}
      iconSrc={iconSrc}
      status={status}
      metaText={formatSyncMeta(response?.last_synced_at ?? null)}
      errorMessage={fetchError ?? response?.error_message ?? undefined}
      emptyMessage={emptyMessage}
      onRetry={() => void handleSyncAndReload()}
      customizeMode={customizeMode}
      onRename={(nextTitle) => void onUpdateConfig(card.id, { ...card.config, title: nextTitle })}
      onRemove={() => void onDeleteCard(card.id)}
      headerActions={
        <div className="flex items-center gap-1">
          {selectField && (
            <select
              aria-label={selectField[1].label}
              value={String(
                card.config.widget_config?.[selectField[0]] ?? selectField[1].default ?? "",
              )}
              onChange={(e) => void handleSelectChange(selectField[0], e.target.value)}
              className="h-6 px-1.5 rounded-[4px] bg-inset border border-border-subtle text-[11px] text-ink-secondary hover:border-border-strong cursor-pointer"
            >
              {selectField[1].options.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            onClick={() => void handleSyncAndReload()}
            disabled={syncing}
            aria-label={`Sync ${title}`}
            title="Sync now"
            className="w-6 h-6 rounded-[4px] flex items-center justify-center text-ink-muted hover:text-ink-primary hover:bg-hover active:scale-[0.98] transition-colors cursor-pointer disabled:opacity-60"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading || syncing ? "animate-spin" : ""}`} />
          </button>
        </div>
      }
    >
      {renderBody()}
    </WidgetShell>
  );
}
