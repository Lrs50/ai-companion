import { apiRequest, streamSse } from "./http";
import type { CompanionMood } from "./preferences";

export type ChatRole = "user" | "assistant";

export interface ChatAttachmentMeta {
  name: string;
  mime_type: string;
}

export interface ImageAttachment {
  name: string;
  mime_type: "image/png" | "image/jpeg" | "image/webp" | "image/gif";
  data_base64: string;
}

export type ActionStatus = "pending" | "applied" | "cancelled" | "reverted";

export type ActionType =
  | "create_space"
  | "rename_space"
  | "delete_space"
  | "create_card"
  | "update_card"
  | "move_card"
  | "delete_card"
  | "add_checklist_item"
  | "toggle_checklist_item"
  | "upsert_memory"
  | "clear_memory"
  | "add_trigger"
  | "update_trigger"
  | "delete_trigger";

export interface CompanionActionPublic {
  id: string;
  thread_id: string;
  message_id: string | null;
  action_type: ActionType;
  summary: string;
  is_destructive: boolean;
  status: ActionStatus;
  can_undo: boolean;
  created_at: string;
  resolved_at: string | null;
}

export interface ChatThread {
  id: string;
  user_id: string;
  title: string;
  is_default_quick_chat: boolean;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  user_id: string;
  thread_id: string | null;
  role: ChatRole;
  content: string;
  attachments: ChatAttachmentMeta[];
  tool_badges: string[];
  actions: CompanionActionPublic[];
  created_at: string;
}

export interface ChatTurnResponse {
  thread_id: string;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  actions: CompanionActionPublic[];
  suggest_full_chat: boolean;
}

export type ChatStreamEventType =
  | "thinking_start"
  | "thinking_end"
  | "token"
  | "tool_start"
  | "tool_end"
  | "companion_signal"
  | "done"
  | "error";

export interface ChatStreamEvent {
  type: ChatStreamEventType;
  text: string;
  tool_name: string | null;
  tool_label: string | null;
  mood: CompanionMood | null;
  perch: string | null;
  error: string | null;
  turn: ChatTurnResponse | null;
  dashboard_mutated: boolean;
}

export interface SendChatOptions {
  images?: ImageAttachment[];
  web_search?: boolean;
  surface?: "speech_box" | "chat_page";
  think_deeper?: boolean;
}

export async function fetchChatThreads(): Promise<ChatThread[]> {
  return apiRequest<ChatThread[]>("/api/chat/threads");
}

export async function createChatThread(title?: string): Promise<ChatThread> {
  return apiRequest<ChatThread>("/api/chat/threads", {
    method: "POST",
    body: JSON.stringify(title !== undefined ? { title } : {}),
  });
}

export async function resetQuickChatThread(): Promise<ChatThread> {
  return apiRequest<ChatThread>("/api/chat/threads/quick-chat/reset", {
    method: "POST",
  });
}

export async function renameChatThread(threadId: string, title: string): Promise<ChatThread> {
  return apiRequest<ChatThread>(`/api/chat/threads/${encodeURIComponent(threadId)}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

export async function deleteChatThread(threadId: string): Promise<void> {
  await apiRequest<void>(`/api/chat/threads/${encodeURIComponent(threadId)}`, {
    method: "DELETE",
  });
}

export async function fetchThreadMessages(threadId: string, limit = 100): Promise<ChatMessage[]> {
  return apiRequest<ChatMessage[]>(
    `/api/chat/threads/${encodeURIComponent(threadId)}/messages?limit=${limit}`,
  );
}

export async function streamThreadMessage(
  threadId: string,
  content: string,
  onEvent: (event: ChatStreamEvent) => void,
  options?: SendChatOptions,
  signal?: AbortSignal,
): Promise<void> {
  await streamSse<ChatStreamEvent>(
    `/api/chat/threads/${encodeURIComponent(threadId)}/stream`,
    {
      content,
      images: options?.images ?? [],
      web_search: options?.web_search ?? true,
      surface: options?.surface ?? "speech_box",
      think_deeper: options?.think_deeper ?? false,
    },
    onEvent,
    signal,
  );
}

export async function confirmChatAction(actionId: string): Promise<CompanionActionPublic> {
  return apiRequest<CompanionActionPublic>(
    `/api/chat/actions/${encodeURIComponent(actionId)}/confirm`,
    { method: "POST" },
  );
}

export async function cancelChatAction(actionId: string): Promise<CompanionActionPublic> {
  return apiRequest<CompanionActionPublic>(
    `/api/chat/actions/${encodeURIComponent(actionId)}/cancel`,
    { method: "POST" },
  );
}

export async function undoChatAction(actionId: string): Promise<CompanionActionPublic> {
  return apiRequest<CompanionActionPublic>(
    `/api/chat/actions/${encodeURIComponent(actionId)}/undo`,
    { method: "POST" },
  );
}

export async function prewarmChat(): Promise<{ status: string }> {
  return apiRequest<{ status: string }>("/api/chat/prewarm", {
    method: "POST",
  });
}

export async function abortChat(): Promise<{ aborted: boolean }> {
  return apiRequest<{ aborted: boolean }>("/api/chat/abort", {
    method: "POST",
  });
}

export async function fetchChatMessages(limit = 50): Promise<ChatMessage[]> {
  return apiRequest<ChatMessage[]>(`/api/chat/messages?limit=${limit}`);
}

export async function sendChatMessage(
  content: string,
  options?: SendChatOptions,
): Promise<ChatTurnResponse> {
  return apiRequest<ChatTurnResponse>("/api/chat/messages", {
    method: "POST",
    body: JSON.stringify({
      content,
      images: options?.images ?? [],
      web_search: options?.web_search ?? true,
      surface: options?.surface ?? "speech_box",
      think_deeper: options?.think_deeper ?? false,
    }),
  });
}
