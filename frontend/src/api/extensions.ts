import { apiRequest } from "./http";

export type WidgetRenderer = "kpi" | "chart" | "breakdown" | "list" | "custom";
export type ExtensionSyncStatus = "idle" | "ok" | "error";

export interface OAuthAuthSpec {
  type: "oauth2";
  provider: "google" | "github" | "custom";
  scopes: string[];
  optional: boolean;
}

export interface ConfigFieldSpec {
  key: string;
  label: string;
  type: "text" | "secret" | "select" | "boolean";
  description?: string | null;
  default?: string | boolean | null;
  required: boolean;
  options: string[];
}

export interface WidgetConfigFieldSpec {
  type: "select" | "text" | "boolean" | "number";
  label: string;
  options: string[];
  default?: string | number | boolean | null;
}

export interface WidgetDeclaration {
  id: string;
  name: string;
  description: string;
  renderer: WidgetRenderer;
  default_w: number;
  default_h: number;
  min_w: number;
  min_h: number;
  max_w: number;
  max_h: number;
  config_schema: Record<string, WidgetConfigFieldSpec>;
}

export interface ExtensionManifest {
  id: string;
  name: string;
  description: string;
  pixel_icon: string;
  sync_interval_minutes: number;
  auth: OAuthAuthSpec | null;
  config_fields: ConfigFieldSpec[];
  data_capabilities: string[];
  widgets: WidgetDeclaration[];
}

export interface UserExtensionState {
  extension_id: string;
  enabled: boolean;
  config: Record<string, unknown>;
  configured_secret_keys: string[];
  oauth_connected: boolean;
  oauth_expires_at: string | null;
  sync_status: ExtensionSyncStatus;
  last_error: string | null;
  last_synced_at: string | null;
}

export interface ExtensionCatalogItem {
  manifest: ExtensionManifest;
  state: UserExtensionState;
  oauth_configured: boolean;
  asset_base_url: string;
  capabilities: string[];
}

export interface ExtensionSyncResult {
  extension_id: string;
  sync_status: ExtensionSyncStatus;
  last_synced_at: string | null;
  last_error: string | null;
  summary: string | null;
}

export interface WidgetDataResponse {
  extension_id: string;
  widget_id: string;
  renderer: WidgetRenderer;
  status: "ready" | "empty" | "stale" | "error";
  payload: Record<string, unknown> | null;
  error_message: string | null;
  last_synced_at: string | null;
}

export interface WidgetActionResponse {
  ok: boolean;
  data: Record<string, unknown>;
}

export async function fetchExtensions(): Promise<ExtensionCatalogItem[]> {
  return apiRequest<ExtensionCatalogItem[]>("/api/extensions");
}

export async function updateExtensionConfig(
  extensionId: string,
  input: {
    enabled?: boolean;
    config?: Record<string, unknown>;
    secrets?: Record<string, string>;
  },
): Promise<ExtensionCatalogItem> {
  return apiRequest<ExtensionCatalogItem>(
    `/api/extensions/${encodeURIComponent(extensionId)}/config`,
    {
      method: "PUT",
      body: JSON.stringify(input),
    },
  );
}

export async function syncAllExtensions(): Promise<ExtensionSyncResult[]> {
  return apiRequest<ExtensionSyncResult[]>("/api/extensions/sync", {
    method: "POST",
  });
}

export async function syncExtension(extensionId: string): Promise<ExtensionSyncResult> {
  return apiRequest<ExtensionSyncResult>(
    `/api/extensions/${encodeURIComponent(extensionId)}/sync`,
    { method: "POST" },
  );
}

export function getExtensionOAuthStartUrl(extensionId: string): string {
  return `/api/extensions/${encodeURIComponent(extensionId)}/oauth/start`;
}

export async function disconnectExtensionOAuth(
  extensionId: string,
): Promise<ExtensionCatalogItem> {
  return apiRequest<ExtensionCatalogItem>(
    `/api/extensions/${encodeURIComponent(extensionId)}/oauth/disconnect`,
    { method: "POST" },
  );
}

export async function fetchExtensionWidgetData(
  extensionId: string,
  widgetId: string,
  config: Record<string, unknown> = {},
): Promise<WidgetDataResponse> {
  return apiRequest<WidgetDataResponse>(
    `/api/extensions/${encodeURIComponent(extensionId)}/widgets/${encodeURIComponent(widgetId)}/data`,
    {
      method: "POST",
      body: JSON.stringify({ config }),
    },
  );
}

export async function runExtensionWidgetAction(
  extensionId: string,
  actionName: string,
  payload: Record<string, unknown>,
): Promise<WidgetActionResponse> {
  return apiRequest<WidgetActionResponse>(
    `/api/extensions/${encodeURIComponent(extensionId)}/actions/${encodeURIComponent(actionName)}`,
    {
      method: "POST",
      body: JSON.stringify({ payload }),
    },
  );
}
