import type { CompanionManifest } from "../features/companion/types";
import { apiRequest } from "./http";

export type CompanionMood =
  | "idle"
  | "happy"
  | "alert"
  | "thinking"
  | "watching_city"
  | "sleeping"
  | "talking";

export interface CompanionSummary {
  id: string;
  name: string;
  asset_base_url: string;
}

export interface UserPreferences {
  user_id: string;
  active_companion_id: string;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
  chat_model: string | null;
  heartbeat_model: string | null;
  updated_at: string;
}

export interface UpdatePreferencesInput {
  active_companion_id?: string | null;
  quiet_hours_start?: string | null;
  quiet_hours_end?: string | null;
  chat_model?: string | null;
  heartbeat_model?: string | null;
}

export async function fetchCompanions(): Promise<CompanionSummary[]> {
  return apiRequest<CompanionSummary[]>("/api/companions");
}

export async function fetchCompanionManifest(companionId: string): Promise<CompanionManifest> {
  return apiRequest<CompanionManifest>(`/api/companions/${encodeURIComponent(companionId)}`);
}

export async function fetchPreferences(): Promise<UserPreferences> {
  return apiRequest<UserPreferences>("/api/preferences");
}

export async function updatePreferences(input: UpdatePreferencesInput): Promise<UserPreferences> {
  return apiRequest<UserPreferences>("/api/preferences", {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}
