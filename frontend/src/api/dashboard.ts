import { apiRequest } from "./http";

export type CoreWidgetId = "core.note" | "core.checklist" | "core.memory";

export interface ChecklistItem {
  id: string;
  text: string;
  done: boolean;
}

export interface CardConfig {
  title?: string | null;
  content?: string | null;
  items?: ChecklistItem[] | null;
  category?: string | null;
  widget_config?: Record<string, string | number | boolean | null> | null;
}

export interface DashboardSpace {
  id: string;
  user_id: string;
  name: string;
  position: number;
  created_at: string;
}

export interface DashboardCard {
  id: string;
  user_id: string;
  space_id: string;
  extension_id: string | null;
  widget_id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  config: CardConfig;
  created_at: string;
  updated_at: string;
}

export interface CardLayoutItem {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface UserMemory {
  user_id: string;
  category: string;
  content_md: string;
  updated_at: string;
}

export async function fetchSpaces(): Promise<DashboardSpace[]> {
  return apiRequest<DashboardSpace[]>("/api/spaces");
}

export async function createSpace(name: string): Promise<DashboardSpace> {
  return apiRequest<DashboardSpace>("/api/spaces", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export async function renameSpace(spaceId: string, name: string): Promise<DashboardSpace> {
  return apiRequest<DashboardSpace>(`/api/spaces/${encodeURIComponent(spaceId)}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
  });
}

export async function deleteSpace(spaceId: string): Promise<void> {
  await apiRequest<void>(`/api/spaces/${encodeURIComponent(spaceId)}`, {
    method: "DELETE",
  });
}

export async function fetchCards(spaceId: string): Promise<DashboardCard[]> {
  return apiRequest<DashboardCard[]>(`/api/spaces/${encodeURIComponent(spaceId)}/cards`);
}

export async function createCard(
  spaceId: string,
  input: {
    widget_id: string;
    extension_id?: string | null;
    x: number;
    y: number;
    w: number;
    h: number;
    config?: CardConfig;
  },
): Promise<DashboardCard> {
  return apiRequest<DashboardCard>(`/api/spaces/${encodeURIComponent(spaceId)}/cards`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateCard(
  cardId: string,
  input: {
    x?: number;
    y?: number;
    w?: number;
    h?: number;
    config?: CardConfig;
  },
): Promise<DashboardCard> {
  return apiRequest<DashboardCard>(`/api/cards/${encodeURIComponent(cardId)}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function deleteCard(cardId: string): Promise<void> {
  await apiRequest<void>(`/api/cards/${encodeURIComponent(cardId)}`, {
    method: "DELETE",
  });
}

export async function saveSpaceLayout(
  spaceId: string,
  items: CardLayoutItem[],
): Promise<DashboardCard[]> {
  return apiRequest<DashboardCard[]>(`/api/spaces/${encodeURIComponent(spaceId)}/layout`, {
    method: "PUT",
    body: JSON.stringify({ items }),
  });
}

export async function fetchMemories(): Promise<UserMemory[]> {
  return apiRequest<UserMemory[]>("/api/memories");
}

export async function saveMemory(category: string, contentMd: string): Promise<UserMemory> {
  return apiRequest<UserMemory>(`/api/memories/${encodeURIComponent(category)}`, {
    method: "PUT",
    body: JSON.stringify({ content_md: contentMd }),
  });
}
