import type { ComponentType } from "react";

export type StandardWidgetRenderer = "kpi" | "chart" | "breakdown" | "list";
export type SeriesTone = "primary" | "positive" | "warm" | "lavender";
export type BadgeTone = "neutral" | "positive" | "warm" | "danger";
export type DeltaTone = "neutral" | "positive" | "negative" | "warm";

export interface KpiWidgetPayload {
  renderer?: "kpi";
  value: string;
  label: string;
  unit?: string | null;
  delta?: string | null;
  delta_tone?: DeltaTone;
  sparkline?: number[];
  empty_message?: string | null;
}

export interface ChartSeriesPayload {
  name: string;
  values: number[];
  tone?: SeriesTone;
}

export interface ChartWidgetPayload {
  renderer?: "chart";
  chart_type?: "bar" | "line";
  labels: string[];
  series: ChartSeriesPayload[];
  summary?: string | null;
  value_prefix?: string | null;
  empty_message?: string | null;
}

export interface BreakdownItemPayload {
  label: string;
  value: number;
  max_value?: number | null;
  display_value?: string | null;
  tone?: SeriesTone;
}

export interface BreakdownWidgetPayload {
  renderer?: "breakdown";
  items: BreakdownItemPayload[];
  empty_message?: string | null;
}

export interface ListItemPayload {
  id: string;
  title: string;
  subtitle?: string | null;
  badge?: string | null;
  badge_tone?: BadgeTone;
  meta?: string | null;
  href?: string | null;
}

export interface ListWidgetPayload {
  renderer?: "list";
  items: ListItemPayload[];
  empty_message?: string | null;
}

export interface CustomWidgetProps<TData = Record<string, unknown>> {
  data: TData;
  config: Record<string, unknown>;
  callAction: (
    actionName: string,
    payload: Record<string, unknown>,
  ) => Promise<Record<string, unknown>>;
  refresh: () => Promise<void>;
  askCompanion?: (prompt: string) => void;
}

export interface ExtensionFrontendModule {
  widgets: Record<string, ComponentType<CustomWidgetProps<Record<string, unknown>>>>;
}
