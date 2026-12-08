import { apiRequest } from "./http";

export type TriggerKind = "time_of_day" | "interval" | "unchecked_by";

export type TriggerImportance = "low" | "normal" | "high";

export interface TriggerSchedule {
  time_hhmm?: string | null;
  interval_minutes?: number | null;
  days_of_week?: number[] | null;
}

export interface CardTrigger {
  id: string;
  user_id: string;
  card_id: string;
  label: string;
  item_ref: string | null;
  trigger_kind: TriggerKind;
  schedule: TriggerSchedule;
  importance: TriggerImportance;
  enabled: boolean;
  last_fired_at: string | null;
  created_at: string;
}

export interface CreateTriggerInput {
  label: string;
  item_ref?: string | null;
  trigger_kind: TriggerKind;
  schedule: TriggerSchedule;
  importance?: TriggerImportance;
  enabled?: boolean;
}

export interface UpdateTriggerInput {
  label?: string;
  item_ref?: string | null;
  trigger_kind?: TriggerKind;
  schedule?: TriggerSchedule;
  importance?: TriggerImportance;
  enabled?: boolean;
}

export async function fetchCardTriggers(cardId: string): Promise<CardTrigger[]> {
  return apiRequest<CardTrigger[]>(`/api/cards/${encodeURIComponent(cardId)}/triggers`);
}

export async function fetchAllTriggers(): Promise<CardTrigger[]> {
  return apiRequest<CardTrigger[]>("/api/triggers");
}

export async function createCardTrigger(
  cardId: string,
  input: CreateTriggerInput,
): Promise<CardTrigger> {
  return apiRequest<CardTrigger>(`/api/cards/${encodeURIComponent(cardId)}/triggers`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateCardTrigger(
  triggerId: string,
  input: UpdateTriggerInput,
): Promise<CardTrigger> {
  return apiRequest<CardTrigger>(`/api/triggers/${encodeURIComponent(triggerId)}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function deleteCardTrigger(triggerId: string): Promise<void> {
  await apiRequest<void>(`/api/triggers/${encodeURIComponent(triggerId)}`, {
    method: "DELETE",
  });
}
