import { apiRequest } from "./http";
import type { CompanionMood } from "./preferences";

export type NudgeTier = "ambient" | "gentle" | "important";
export type EventOutcome = "engaged" | "dismissed" | "ignored" | "less_like_this";
export type HeartbeatRunStatus =
  | "quiet_hours"
  | "no_due_triggers"
  | "suppressed"
  | "silent"
  | "nudged";

export interface CompanionEvent {
  id: string;
  user_id: string;
  event_type: string;
  topic: string | null;
  tier: NudgeTier | null;
  payload: Record<string, unknown>;
  outcome: EventOutcome | null;
  created_at: string;
}

export interface HeartbeatRunResult {
  status: HeartbeatRunStatus;
  evaluated_triggers: number;
  event: CompanionEvent | null;
  reason: string | null;
}

export interface CompanionNudgePayload {
  event_id: string;
  topic: string | null;
  tier: NudgeTier;
  message: string;
  mood: CompanionMood;
  card_id: string | null;
  card_title: string | null;
  trigger_id: string | null;
  trigger_label: string | null;
  companion_id: string;
  companion_name: string;
  created_at: string;
}

export async function runHeartbeatCheck(force = false): Promise<HeartbeatRunResult> {
  return apiRequest<HeartbeatRunResult>("/api/heartbeat/run", {
    method: "POST",
    body: JSON.stringify({ force }),
  });
}

export async function fetchRecentEvents(limit = 20): Promise<CompanionEvent[]> {
  return apiRequest<CompanionEvent[]>(`/api/events/recent?limit=${encodeURIComponent(limit)}`);
}

export async function submitEventFeedback(
  eventId: string,
  outcome: EventOutcome,
): Promise<CompanionEvent> {
  return apiRequest<CompanionEvent>(`/api/events/${encodeURIComponent(eventId)}/feedback`, {
    method: "POST",
    body: JSON.stringify({ outcome }),
  });
}
