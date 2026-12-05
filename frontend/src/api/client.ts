export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export interface User {
  id: string;
  email: string;
  display_name: string;
  created_at: string;
}

export interface DashboardSpace {
  id: string;
  user_id: string;
  name: string;
  position: number;
  created_at: string;
}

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
}

export interface DashboardCard {
  id: string;
  user_id: string;
  space_id: string;
  extension_id: string | null;
  widget_id: CoreWidgetId;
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

export interface ChatMessage {
  id: string;
  user_id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

export interface ChatTurnResponse {
  user_message: ChatMessage;
  assistant_message: ChatMessage;
}

function extractErrorDetail(payload: unknown, fallback: string): string {
  if (typeof payload === "object" && payload !== null && "detail" in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0];
      if (typeof first === "object" && first !== null && "msg" in first) {
        const msg = (first as { msg: unknown }).msg;
        if (typeof msg === "string") {
          return msg;
        }
      }
    }
  }
  return fallback;
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, {
    ...init,
    headers,
    credentials: "include",
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  const payload: unknown = text ? JSON.parse(text) : null;
  if (!response.ok) {
    throw new ApiError(
      response.status,
      extractErrorDetail(payload, `Request failed (${response.status})`),
    );
  }
  return payload as T;
}

export async function fetchMe(): Promise<User | null> {
  try {
    const data = await apiRequest<{ user: User }>("/api/auth/me");
    return data.user;
  } catch (err: unknown) {
    if (err instanceof ApiError && err.status === 401) {
      return null;
    }
    throw err;
  }
}

export async function registerUser(input: {
  email: string;
  password: string;
  display_name: string;
}): Promise<User> {
  const data = await apiRequest<{ user: User }>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return data.user;
}

export async function loginUser(input: { email: string; password: string }): Promise<User> {
  const data = await apiRequest<{ user: User }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return data.user;
}

export async function logoutUser(): Promise<void> {
  await apiRequest<void>("/api/auth/logout", { method: "POST" });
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
    widget_id: CoreWidgetId;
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

export async function fetchChatMessages(limit = 50): Promise<ChatMessage[]> {
  return apiRequest<ChatMessage[]>(`/api/chat/messages?limit=${limit}`);
}

export async function sendChatMessage(content: string): Promise<ChatTurnResponse> {
  return apiRequest<ChatTurnResponse>("/api/chat/messages", {
    method: "POST",
    body: JSON.stringify({ content }),
  });
}
