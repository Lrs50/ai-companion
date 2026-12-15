import type { ComponentType } from "react";
import type { CustomWidgetProps, ExtensionFrontendModule } from "./types";

const discoveredModules = import.meta.glob<ExtensionFrontendModule>(
  "../../../extensions/*/frontend/index.tsx",
  { eager: true, import: "default" },
);

const customWidgets = new Map<
  string,
  ComponentType<CustomWidgetProps<Record<string, unknown>>>
>();

for (const mod of Object.values(discoveredModules)) {
  if (!mod || typeof mod !== "object" || !mod.widgets) {
    continue;
  }
  for (const [widgetId, Component] of Object.entries(mod.widgets)) {
    customWidgets.set(widgetId, Component);
  }
}

export function getCustomWidgetComponent(
  widgetId: string,
): ComponentType<CustomWidgetProps<Record<string, unknown>>> | null {
  return customWidgets.get(widgetId) ?? null;
}
