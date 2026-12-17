import { useMemo, useState } from "react";
import { Check, Link2, RefreshCw, Sparkles, Unlink, X } from "lucide-react";
import {
  disconnectExtensionOAuth,
  getExtensionOAuthStartUrl,
  syncExtension,
  updateExtensionConfig,
  type DashboardSpace,
  type ExtensionCatalogItem,
} from "../../api";
import { PixelIcon } from "../../sdk";
import { ExtensionWidgetRow } from "./ExtensionWidgetRow";

interface ExtensionDetailPaneProps {
  item: ExtensionCatalogItem;
  companionName: string;
  spaces: DashboardSpace[];
  defaultSpace: DashboardSpace | null;
  placedSpacesByWidgetId: Record<string, string[]>;
  oauthNotice?: string | null;
  onDismissOAuthNotice?: () => void;
  onExtensionsChanged: () => Promise<void>;
  onAddWidgetToSpace: (
    spaceId: string,
    item: { widgetId: string; extensionId: string; w: number; h: number },
  ) => Promise<void>;
  onAskCompanion: (prompt: string) => void;
}

function providerLabel(provider: string): string {
  if (provider === "google") {
    return "Google";
  }
  if (provider === "github") {
    return "GitHub";
  }
  return "Account";
}

function buildConfigDraft(item: ExtensionCatalogItem): Record<string, string | boolean> {
  const draft: Record<string, string | boolean> = {};
  for (const field of item.manifest.config_fields) {
    if (field.type === "secret") {
      continue;
    }
    const existing = item.state.config[field.key];
    if (typeof existing === "boolean" || typeof existing === "string") {
      draft[field.key] = existing;
    } else if (field.default !== undefined && field.default !== null) {
      draft[field.key] = field.default;
    } else {
      draft[field.key] = field.type === "boolean" ? false : "";
    }
  }
  return draft;
}

function buildSetupPrompt(item: ExtensionCatalogItem): string {
  if (item.manifest.id === "finance") {
    const url =
      typeof item.state.config.spreadsheet_url === "string"
        ? item.state.config.spreadsheet_url.trim()
        : "";
    return url
      ? `Inspect my connected Finance Sheet (${url}), map its layout, and tell me if anything is unclear.`
      : "Help me set up my Finance Sheet extension and map my Google Sheet.";
  }
  return `Help me set up and verify my ${item.manifest.name} extension.`;
}

export function ExtensionDetailPane({
  item,
  companionName,
  spaces,
  defaultSpace,
  placedSpacesByWidgetId,
  oauthNotice,
  onDismissOAuthNotice,
  onExtensionsChanged,
  onAddWidgetToSpace,
  onAskCompanion,
}: ExtensionDetailPaneProps) {
  const [configDraft, setConfigDraft] = useState<Record<string, string | boolean>>(() =>
    buildConfigDraft(item),
  );
  const [secretDraft, setSecretDraft] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [toggling, setToggling] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  const baselineConfig = useMemo(() => buildConfigDraft(item), [item]);
  const isDirty = useMemo(() => {
    for (const field of item.manifest.config_fields) {
      if (field.type === "secret") {
        if ((secretDraft[field.key] ?? "").trim().length > 0) {
          return true;
        }
        continue;
      }
      if (configDraft[field.key] !== baselineConfig[field.key]) {
        return true;
      }
    }
    return false;
  }, [baselineConfig, configDraft, item.manifest.config_fields, secretDraft]);

  const iconSrc = `${item.asset_base_url}/${item.manifest.pixel_icon.replace(/^assets\//, "")}`;

  async function handleToggleEnabled() {
    setToggling(true);
    setFeedback(null);
    try {
      await updateExtensionConfig(item.manifest.id, {
        enabled: !item.state.enabled,
      });
      await onExtensionsChanged();
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not update extension state.",
      });
    } finally {
      setToggling(false);
    }
  }

  async function handleSaveConfig() {
    setSaving(true);
    setFeedback(null);
    try {
      const secretsToSend: Record<string, string> = {};
      for (const [key, val] of Object.entries(secretDraft)) {
        if (val.trim()) {
          secretsToSend[key] = val.trim();
        }
      }
      await updateExtensionConfig(item.manifest.id, {
        enabled: true,
        config: configDraft,
        secrets: Object.keys(secretsToSend).length > 0 ? secretsToSend : undefined,
      });
      setSecretDraft({});
      await onExtensionsChanged();
      setFeedback({ kind: "ok", text: "Saved" });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not save settings.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleSync() {
    setSyncing(true);
    setFeedback(null);
    try {
      const result = await syncExtension(item.manifest.id);
      await onExtensionsChanged();
      setFeedback(
        result.sync_status === "ok"
          ? { kind: "ok", text: "Synced" }
          : { kind: "error", text: result.last_error ?? "Sync failed." },
      );
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Sync failed.",
      });
    } finally {
      setSyncing(false);
    }
  }

  async function handleDisconnect() {
    setSaving(true);
    setFeedback(null);
    try {
      await disconnectExtensionOAuth(item.manifest.id);
      await onExtensionsChanged();
      setFeedback({ kind: "ok", text: "Disconnected" });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not disconnect.",
      });
    } finally {
      setSaving(false);
    }
  }

  const showCompanionSetup =
    item.state.oauth_connected &&
    (item.manifest.id === "finance" || item.manifest.config_fields.length > 0);

  return (
    <div className="max-w-[640px] mx-auto px-6 py-5 space-y-4">
      {oauthNotice && (
        <div className="rounded-[6px] bg-surface border border-border-focus px-3 py-2 flex items-center justify-between gap-2 text-[12px] text-ink-primary">
          <span>{oauthNotice}</span>
          {onDismissOAuthNotice && (
            <button
              type="button"
              onClick={onDismissOAuthNotice}
              aria-label="Dismiss notice"
              className="text-ink-muted hover:text-ink-primary cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      )}

      <div className="flex items-start justify-between gap-4 pb-3 border-b border-border-subtle">
        <div className="flex items-start gap-3 min-w-0">
          <PixelIcon src={iconSrc} size={32} />
          <div className="min-w-0">
            <h1 className="text-[16px] font-semibold tracking-[-0.015em] text-ink-primary truncate">
              {item.manifest.name}
            </h1>
            <p className="text-[12px] text-ink-secondary leading-[1.4] mt-0.5">
              {item.manifest.description}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0 pt-0.5">
          <button
            type="button"
            role="switch"
            aria-checked={item.state.enabled}
            aria-label={`Enable ${item.manifest.name}`}
            disabled={toggling}
            onClick={() => void handleToggleEnabled()}
            className={`w-9 h-5 rounded-full border transition-colors relative cursor-pointer disabled:opacity-50 ${
              item.state.enabled
                ? "bg-accent border-accent"
                : "bg-inset border-border-strong"
            }`}
          >
            <span
              className={`block w-3.5 h-3.5 rounded-full transition-transform ${
                item.state.enabled
                  ? "translate-x-[18px] bg-ink-on-accent"
                  : "translate-x-[2px] bg-ink-secondary"
              }`}
            />
          </button>

          <button
            type="button"
            onClick={() => void handleSync()}
            disabled={syncing || !item.state.enabled}
            className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-default text-ink-primary hover:bg-hover hover:border-border-strong active:scale-[0.98] text-[12px] font-medium inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${syncing ? "animate-spin" : ""}`} />
            <span>{syncing ? "Syncing" : "Sync"}</span>
          </button>
        </div>
      </div>

      {item.state.sync_status === "error" && item.state.last_error && (
        <div
          role="alert"
          className="rounded-[6px] border border-danger/35 px-3 py-2 flex items-center justify-between gap-3"
          style={{ backgroundColor: "var(--color-status-danger-muted)" }}
        >
          <p className="text-[12px] text-danger leading-[1.35] break-words min-w-0">
            {item.state.last_error}
          </p>
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => void handleSync()}
              disabled={syncing}
              className="h-6 px-2 rounded-[4px] bg-surface border border-border-strong text-[11px] font-medium text-ink-primary hover:bg-hover cursor-pointer"
            >
              Retry
            </button>
            <button
              type="button"
              onClick={() =>
                onAskCompanion(
                  `My ${item.manifest.name} extension hit a sync error: "${item.state.last_error}". Help me fix it.`,
                )
              }
              className="h-6 px-2 rounded-[4px] bg-surface border border-border-strong text-[11px] font-medium text-ink-primary hover:bg-hover cursor-pointer"
            >
              Ask {companionName}
            </button>
          </div>
        </div>
      )}

      {item.manifest.auth && (
        <section className="space-y-1.5">
          <h2 className="text-[11px] font-medium tracking-[0.02em] uppercase text-ink-muted">
            Connection
          </h2>
          <div className="rounded-[6px] bg-surface border border-border-default px-3 py-2 flex items-center justify-between gap-3">
            <div className="flex items-center gap-2 min-w-0">
              <span
                className="w-2 h-2 rounded-full shrink-0"
                style={{
                  backgroundColor: item.state.oauth_connected
                    ? "var(--color-status-positive)"
                    : "transparent",
                  border: item.state.oauth_connected
                    ? "none"
                    : "1.5px solid var(--color-text-muted)",
                }}
              />
              <span className="text-[13px] text-ink-primary truncate">
                {providerLabel(item.manifest.auth.provider)} ·{" "}
                <span className="text-ink-secondary">
                  {item.state.oauth_connected ? "Connected" : "Not connected"}
                </span>
              </span>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              {showCompanionSetup && (
                <button
                  type="button"
                  onClick={() => onAskCompanion(buildSetupPrompt(item))}
                  className="h-7 px-2.5 rounded-[4px] border border-accent/50 text-accent hover:bg-hover text-[12px] font-medium inline-flex items-center gap-1.5 cursor-pointer"
                  style={{ backgroundColor: "var(--color-accent-muted)" }}
                >
                  <Sparkles className="w-3 h-3" />
                  <span>Set up with {companionName}</span>
                </button>
              )}

              {item.state.oauth_connected ? (
                <button
                  type="button"
                  onClick={() => void handleDisconnect()}
                  disabled={saving}
                  className="h-7 px-2.5 rounded-[4px] bg-elevated border border-border-default text-ink-secondary hover:text-ink-primary hover:border-border-strong text-[12px] inline-flex items-center gap-1 cursor-pointer"
                >
                  <Unlink className="w-3 h-3" />
                  <span>Disconnect</span>
                </button>
              ) : item.oauth_configured ? (
                <a
                  href={getExtensionOAuthStartUrl(item.manifest.id)}
                  className="h-7 px-2.5 rounded-[4px] bg-accent text-ink-on-accent font-semibold hover:bg-accent-hover text-[12px] inline-flex items-center gap-1"
                >
                  <Link2 className="w-3 h-3" />
                  <span>Connect {providerLabel(item.manifest.auth.provider)}</span>
                </a>
              ) : (
                <span className="text-[11px] text-ink-muted">Not configured on server</span>
              )}
            </div>
          </div>
        </section>
      )}

      {item.manifest.config_fields.length > 0 && (
        <section className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-[11px] font-medium tracking-[0.02em] uppercase text-ink-muted">
              Settings
            </h2>
            {isDirty ? (
              <button
                type="button"
                onClick={() => void handleSaveConfig()}
                disabled={saving}
                className="h-6 px-2.5 rounded-[4px] bg-accent text-ink-on-accent font-semibold hover:bg-accent-hover text-[11px] inline-flex items-center gap-1 cursor-pointer disabled:opacity-60"
              >
                <Check className="w-3 h-3" />
                <span>{saving ? "Saving..." : "Save"}</span>
              </button>
            ) : feedback?.kind === "error" ? (
              <span className="text-[11px] text-danger">{feedback.text}</span>
            ) : (
              <span className="text-[11px] text-positive inline-flex items-center gap-1">
                <Check className="w-3 h-3" />
                <span>{feedback?.text ?? "Saved"}</span>
              </span>
            )}
          </div>

          <div className="rounded-[6px] bg-surface border border-border-default p-3 space-y-2.5">
            {item.manifest.config_fields.map((field) => {
              if (field.type === "secret") {
                const alreadySet = item.state.configured_secret_keys.includes(field.key);
                return (
                  <label key={field.key} className="block space-y-1">
                    <span className="text-[12px] text-ink-secondary">{field.label}</span>
                    <input
                      type="password"
                      value={secretDraft[field.key] ?? ""}
                      onChange={(e) =>
                        setSecretDraft((prev) => ({ ...prev, [field.key]: e.target.value }))
                      }
                      placeholder={alreadySet ? "Saved securely (enter to replace)" : "Enter value"}
                      className="w-full h-8 px-2.5 rounded-[4px] bg-inset border border-border-default focus:border-border-focus focus:outline-none text-[12px] text-ink-primary placeholder:text-ink-muted"
                    />
                  </label>
                );
              }
              if (field.type === "boolean") {
                return (
                  <label
                    key={field.key}
                    className="flex items-center justify-between gap-2 text-[12px] text-ink-primary cursor-pointer"
                  >
                    <span>{field.label}</span>
                    <input
                      type="checkbox"
                      checked={Boolean(configDraft[field.key])}
                      onChange={(e) =>
                        setConfigDraft((prev) => ({ ...prev, [field.key]: e.target.checked }))
                      }
                      className="accent-[var(--color-accent-primary)]"
                    />
                  </label>
                );
              }
              if (field.type === "select") {
                return (
                  <label key={field.key} className="block space-y-1">
                    <span className="text-[12px] text-ink-secondary">{field.label}</span>
                    <select
                      value={String(configDraft[field.key] ?? "")}
                      onChange={(e) =>
                        setConfigDraft((prev) => ({ ...prev, [field.key]: e.target.value }))
                      }
                      className="w-full h-8 px-2.5 rounded-[4px] bg-inset border border-border-default focus:border-border-focus focus:outline-none text-[12px] text-ink-primary"
                    >
                      {field.options.map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  </label>
                );
              }
              return (
                <label key={field.key} className="block space-y-1">
                  <span className="text-[12px] text-ink-secondary">{field.label}</span>
                  <input
                    type="text"
                    value={String(configDraft[field.key] ?? "")}
                    onChange={(e) =>
                      setConfigDraft((prev) => ({ ...prev, [field.key]: e.target.value }))
                    }
                    placeholder={field.description ?? ""}
                    className="w-full h-8 px-2.5 rounded-[4px] bg-inset border border-border-default focus:border-border-focus focus:outline-none text-[12px] text-ink-primary placeholder:text-ink-muted"
                  />
                </label>
              );
            })}
          </div>
        </section>
      )}

      {item.manifest.widgets.length > 0 && (
        <section className="space-y-1.5">
          <h2 className="text-[11px] font-medium tracking-[0.02em] uppercase text-ink-muted">
            Widgets
          </h2>
          <div className="rounded-[6px] bg-surface border border-border-default divide-y divide-border-subtle">
            {item.manifest.widgets.map((widget) => (
              <ExtensionWidgetRow
                key={widget.id}
                widget={widget}
                extensionId={item.manifest.id}
                spaces={spaces}
                defaultSpace={defaultSpace}
                placedSpaces={placedSpacesByWidgetId[widget.id] ?? []}
                onAddWidgetToSpace={onAddWidgetToSpace}
              />
            ))}
          </div>
        </section>
      )}

      {item.capabilities.length > 0 && (
        <div className="pt-1 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-ink-muted mr-1">{companionName} can:</span>
          {item.capabilities.map((cap) => (
            <span
              key={cap}
              className="px-2 py-0.5 rounded-[4px] bg-surface border border-border-subtle text-[11px] text-ink-secondary"
            >
              {cap}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
