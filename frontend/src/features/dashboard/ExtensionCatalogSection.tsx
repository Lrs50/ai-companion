import { useState } from "react";
import { Check, Link2, Plus, RefreshCw, Settings2, Unlink } from "lucide-react";
import {
  disconnectExtensionOAuth,
  getExtensionOAuthStartUrl,
  syncExtension,
  updateExtensionConfig,
  type ExtensionCatalogItem,
} from "../../api";
import { PixelIcon } from "../../sdk";

interface ExtensionCatalogSectionProps {
  extensions: ExtensionCatalogItem[];
  syncingAll?: boolean;
  onSyncAll?: () => Promise<void>;
  onExtensionsChanged: () => Promise<void>;
  onAddWidget: (item: {
    widgetId: string;
    extensionId: string;
    w: number;
    h: number;
  }) => Promise<void>;
}

function providerDisplayName(provider: string): string {
  if (provider === "google") {
    return "Google";
  }
  if (provider === "github") {
    return "GitHub";
  }
  return "Account";
}

function ExtensionCardEntry({
  item,
  onExtensionsChanged,
  onAddWidget,
}: {
  item: ExtensionCatalogItem;
  onExtensionsChanged: () => Promise<void>;
  onAddWidget: ExtensionCatalogSectionProps["onAddWidget"];
}) {
  const [configOpen, setConfigOpen] = useState(false);
  const [configDraft, setConfigDraft] = useState<Record<string, string | boolean>>(() => {
    const initial: Record<string, string | boolean> = {};
    for (const field of item.manifest.config_fields) {
      if (field.type === "secret") {
        continue;
      }
      const existing = item.state.config[field.key];
      if (typeof existing === "boolean" || typeof existing === "string") {
        initial[field.key] = existing;
      } else if (field.default !== undefined && field.default !== null) {
        initial[field.key] = field.default;
      } else {
        initial[field.key] = field.type === "boolean" ? false : "";
      }
    }
    return initial;
  });
  const [secretDraft, setSecretDraft] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const iconSrc = `${item.asset_base_url}/${item.manifest.pixel_icon.replace(/^assets\//, "")}`;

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
      setFeedback("Saved.");
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Could not save settings.");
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
          ? "Synced."
          : (result.last_error ?? "Sync failed."),
      );
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Sync failed.");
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
      setFeedback("Disconnected.");
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Could not disconnect.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-[6px] bg-elevated border border-border-default p-3 space-y-3">
      <div className="flex items-start gap-3">
        <PixelIcon src={iconSrc} size={32} />
        <div className="flex-1 min-w-0 space-y-1">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="text-[14px] font-semibold tracking-[-0.01em] text-ink-primary truncate">
                {item.manifest.name}
              </span>
              {item.state.oauth_connected && (
                <span
                  className="px-1.5 py-0.5 rounded-[2px] text-[10px] font-medium shrink-0"
                  style={{
                    color: "var(--color-status-positive)",
                    backgroundColor: "var(--color-status-positive-muted)",
                  }}
                >
                  Connected
                </span>
              )}
            </div>

            <div className="flex items-center gap-1 shrink-0">
              <button
                type="button"
                onClick={() => void handleSync()}
                disabled={syncing}
                title="Sync now"
                aria-label={`Sync ${item.manifest.name}`}
                className="w-7 h-7 rounded-[4px] bg-surface border border-border-strong text-ink-secondary hover:text-ink-primary hover:bg-hover active:scale-[0.98] flex items-center justify-center cursor-pointer"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${syncing ? "animate-spin" : ""}`} />
              </button>
              <button
                type="button"
                onClick={() => setConfigOpen((prev) => !prev)}
                title="Configure"
                aria-label={`Configure ${item.manifest.name}`}
                className="w-7 h-7 rounded-[4px] bg-surface border border-border-strong text-ink-secondary hover:text-ink-primary hover:bg-hover active:scale-[0.98] flex items-center justify-center cursor-pointer"
              >
                <Settings2 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
          <p className="text-[12px] text-ink-secondary leading-[1.35]">
            {item.manifest.description}
          </p>
          {item.state.sync_status === "error" && item.state.last_error && (
            <p
              className="text-[11px] text-danger leading-[1.35] rounded-[4px] border border-danger/30 px-2 py-1 mt-1 break-words"
              style={{ backgroundColor: "var(--color-status-danger-muted)" }}
              role="alert"
            >
              {item.state.last_error}
            </p>
          )}
        </div>
      </div>

      {configOpen && (
        <div className="rounded-[4px] bg-surface border border-border-subtle p-2.5 space-y-2.5">
          {item.manifest.auth && (
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12px] text-ink-secondary">
                {providerDisplayName(item.manifest.auth.provider)} account
              </span>
              {item.state.oauth_connected ? (
                <button
                  type="button"
                  onClick={() => void handleDisconnect()}
                  disabled={saving}
                  className="h-7 px-2.5 rounded-[4px] bg-elevated border border-border-strong text-ink-primary hover:bg-hover text-[12px] inline-flex items-center gap-1 cursor-pointer"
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
                  <span>Connect {providerDisplayName(item.manifest.auth.provider)}</span>
                </a>
              ) : (
                <span className="text-[11px] text-ink-muted">Not configured on server</span>
              )}
            </div>
          )}

          {item.manifest.config_fields.map((field) => {
            if (field.type === "secret") {
              const alreadySet = item.state.configured_secret_keys.includes(field.key);
              return (
                <label key={field.key} className="block space-y-1">
                  <span className="text-[11px] text-ink-secondary">{field.label}</span>
                  <input
                    type="password"
                    value={secretDraft[field.key] ?? ""}
                    onChange={(e) =>
                      setSecretDraft((prev) => ({ ...prev, [field.key]: e.target.value }))
                    }
                    placeholder={alreadySet ? "Saved securely (enter to replace)" : "Enter value"}
                    className="w-full h-[30px] px-2 rounded-[4px] bg-inset border border-border-strong text-[12px] text-ink-primary placeholder:text-ink-muted"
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
                  <span className="text-[11px] text-ink-secondary">{field.label}</span>
                  <select
                    value={String(configDraft[field.key] ?? "")}
                    onChange={(e) =>
                      setConfigDraft((prev) => ({ ...prev, [field.key]: e.target.value }))
                    }
                    className="w-full h-[30px] px-2 rounded-[4px] bg-inset border border-border-strong text-[12px] text-ink-primary"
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
                <span className="text-[11px] text-ink-secondary">{field.label}</span>
                <input
                  type="text"
                  value={String(configDraft[field.key] ?? "")}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({ ...prev, [field.key]: e.target.value }))
                  }
                  className="w-full h-[30px] px-2 rounded-[4px] bg-inset border border-border-strong text-[12px] text-ink-primary"
                />
              </label>
            );
          })}

          {item.manifest.config_fields.length > 0 && (
            <div className="flex items-center justify-between gap-2 pt-1">
              <span className="text-[11px] text-ink-muted truncate">{feedback ?? ""}</span>
              <button
                type="button"
                onClick={() => void handleSaveConfig()}
                disabled={saving}
                className="h-7 px-2.5 rounded-[4px] bg-accent text-ink-on-accent font-semibold hover:bg-accent-hover text-[12px] inline-flex items-center gap-1 cursor-pointer"
              >
                <Check className="w-3 h-3" />
                <span>{saving ? "Saving..." : "Save"}</span>
              </button>
            </div>
          )}

          {item.manifest.config_fields.length === 0 && feedback && (
            <p className="text-[11px] text-ink-muted">{feedback}</p>
          )}
        </div>
      )}

      {item.manifest.widgets.length > 0 && (
        <div className="space-y-1.5 pt-1 border-t border-border-subtle">
          {item.manifest.widgets.map((widget) => (
            <div key={widget.id} className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-[12px] font-medium text-ink-primary truncate">
                  {widget.name}
                </div>
                {widget.description && (
                  <div className="text-[11px] text-ink-muted truncate">{widget.description}</div>
                )}
              </div>
              <button
                type="button"
                onClick={() =>
                  void onAddWidget({
                    widgetId: widget.id,
                    extensionId: item.manifest.id,
                    w: widget.default_w,
                    h: widget.default_h,
                  })
                }
                className="h-7 px-2.5 rounded-[4px] bg-surface border border-border-strong text-ink-primary hover:bg-hover active:scale-[0.98] text-[12px] inline-flex items-center gap-1 shrink-0 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Add</span>
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function ExtensionCatalogSection({
  extensions,
  syncingAll = false,
  onSyncAll,
  onExtensionsChanged,
  onAddWidget,
}: ExtensionCatalogSectionProps) {
  const hasEnabled = extensions.some((ext) => ext.state.enabled);

  return (
    <div className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[11px] font-medium tracking-[0.02em] uppercase text-ink-muted">
          Extensions
        </h3>
        {hasEnabled && onSyncAll && (
          <button
            type="button"
            onClick={() => void onSyncAll()}
            disabled={syncingAll}
            className="h-6 px-2 rounded-[4px] bg-surface border border-border-strong text-ink-secondary hover:text-ink-primary hover:bg-hover active:scale-[0.98] text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer disabled:opacity-60"
          >
            <RefreshCw className={`w-3 h-3 ${syncingAll ? "animate-spin" : ""}`} />
            <span>{syncingAll ? "Syncing..." : "Sync all"}</span>
          </button>
        )}
      </div>

      {extensions.length === 0 ? (
        <div className="rounded-[6px] border border-dashed border-border-default p-3 text-[12px] text-ink-muted">
          No extensions installed yet.
        </div>
      ) : (
        extensions.map((item) => (
          <ExtensionCardEntry
            key={item.manifest.id}
            item={item}
            onExtensionsChanged={onExtensionsChanged}
            onAddWidget={onAddWidget}
          />
        ))
      )}
    </div>
  );
}
