import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { StringEnum } from "@earendil-works/pi-ai";
import { Type } from "typebox";

interface BridgeResult {
  ok: boolean;
  summary: string;
  data?: Record<string, unknown>;
}

interface SystemPromptPayload {
  system_prompt?: string;
}

export default function companionToolsExtension(pi: ExtensionAPI) {
  const bridgeUrl = process.env.COMPANION_BRIDGE_URL ?? "";
  const bridgeToken = process.env.COMPANION_BRIDGE_TOKEN ?? "";
  const webSearchEnabled = process.env.COMPANION_WEB_SEARCH !== "0";

  async function callBridge(
    toolName: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
  ) {
    if (!bridgeUrl) {
      const errorResult: BridgeResult = {
        ok: false,
        summary: "Companion bridge URL is not configured.",
        data: {},
      };
      return {
        content: [{ type: "text" as const, text: JSON.stringify(errorResult) }],
        details: errorResult,
        isError: true,
      };
    }

    try {
      const response = await fetch(bridgeUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${bridgeToken}`,
        },
        body: JSON.stringify({
          tool_name: toolName,
          arguments: args,
        }),
        signal,
      });

      if (!response.ok) {
        const errorResult: BridgeResult = {
          ok: false,
          summary: `Bridge request failed with status ${response.status}.`,
          data: {},
        };
        return {
          content: [{ type: "text" as const, text: JSON.stringify(errorResult) }],
          details: errorResult,
          isError: true,
        };
      }

      const result = (await response.json()) as BridgeResult;
      return {
        content: [{ type: "text" as const, text: JSON.stringify(result) }],
        details: result,
        isError: result.ok === false,
      };
    } catch (error) {
      const message = error instanceof Error ? error.message : "Bridge request failed.";
      const errorResult: BridgeResult = {
        ok: false,
        summary: message,
        data: {},
      };
      return {
        content: [{ type: "text" as const, text: JSON.stringify(errorResult) }],
        details: errorResult,
        isError: true,
      };
    }
  }

  pi.on("before_agent_start", async () => {
    if (!bridgeUrl) {
      return undefined;
    }

    try {
      const promptUrl = new URL("/system-prompt", bridgeUrl).toString();
      const response = await fetch(promptUrl, {
        method: "GET",
        headers: {
          Authorization: `Bearer ${bridgeToken}`,
        },
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) {
        return undefined;
      }
      const payload = (await response.json()) as SystemPromptPayload;
      if (typeof payload.system_prompt === "string" && payload.system_prompt.trim()) {
        return { systemPrompt: payload.system_prompt };
      }
    } catch {
      return undefined;
    }

    return undefined;
  });

  pi.registerTool({
    name: "list_spaces",
    label: "List Spaces",
    description: "List all dashboard spaces owned by the user.",
    parameters: Type.Object({}),
    async execute(_toolCallId, params, signal) {
      return callBridge("list_spaces", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "create_space",
    label: "Create Space",
    description: "Create a new dashboard space.",
    parameters: Type.Object({
      name: Type.String({ description: "Display name for the new space." }),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("create_space", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "rename_space",
    label: "Rename Space",
    description: "Rename an existing dashboard space.",
    parameters: Type.Object({
      space_id: Type.String({ description: "ID of the space to rename." }),
      name: Type.String({ description: "New display name for the space." }),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("rename_space", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "delete_space",
    label: "Delete Space",
    description: "Delete a dashboard space and its cards.",
    parameters: Type.Object({
      space_id: Type.String({ description: "ID of the space to delete." }),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("delete_space", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "list_cards",
    label: "List Cards",
    description: "List dashboard cards, optionally filtered to one space.",
    parameters: Type.Object({
      space_id: Type.Optional(
        Type.String({ description: "Optional space ID to filter cards." }),
      ),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("list_cards", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "create_card",
    label: "Create Card",
    description: "Create a note, checklist, or memory card inside a dashboard space.",
    parameters: Type.Object({
      space_id: Type.String({ description: "Target dashboard space ID." }),
      widget_id: StringEnum(["core.note", "core.checklist", "core.memory"] as const, {
        description: "Card widget type.",
      }),
      title: Type.Optional(Type.String({ description: "Card title." })),
      content: Type.Optional(Type.String({ description: "Markdown body for note cards." })),
      items: Type.Optional(
        Type.Array(Type.String(), { description: "Initial checklist item labels." }),
      ),
      category: Type.Optional(Type.String({ description: "Memory category for memory cards." })),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("create_card", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "update_card",
    label: "Update Card",
    description: "Update the title, content, or memory category of an existing card.",
    parameters: Type.Object({
      card_id: Type.String({ description: "ID of the card to update." }),
      title: Type.Optional(Type.String({ description: "Updated card title." })),
      content: Type.Optional(Type.String({ description: "Updated markdown content." })),
      category: Type.Optional(Type.String({ description: "Updated memory category." })),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("update_card", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "move_card",
    label: "Move Card",
    description: "Move or resize a dashboard card on the grid.",
    parameters: Type.Object({
      card_id: Type.String({ description: "ID of the card to move." }),
      x: Type.Number({ description: "Target grid column position." }),
      y: Type.Number({ description: "Target grid row position." }),
      w: Type.Optional(Type.Number({ description: "Optional grid width." })),
      h: Type.Optional(Type.Number({ description: "Optional grid height." })),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("move_card", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "delete_card",
    label: "Delete Card",
    description: "Delete a dashboard card.",
    parameters: Type.Object({
      card_id: Type.String({ description: "ID of the card to delete." }),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("delete_card", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "add_checklist_item",
    label: "Add Checklist Item",
    description: "Append a new unchecked item to a checklist card.",
    parameters: Type.Object({
      card_id: Type.String({ description: "ID of the checklist card." }),
      text: Type.String({ description: "Text for the new checklist item." }),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("add_checklist_item", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "toggle_checklist_item",
    label: "Toggle Checklist Item",
    description: "Check, uncheck, or toggle an item in a checklist card.",
    parameters: Type.Object({
      card_id: Type.String({ description: "ID of the checklist card." }),
      item_id: Type.Optional(Type.String({ description: "Exact checklist item ID." })),
      item_text: Type.Optional(
        Type.String({ description: "Item label to match when item_id is not known." }),
      ),
      done: Type.Optional(
        Type.Boolean({ description: "Explicit done state; omit to toggle." }),
      ),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("toggle_checklist_item", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "list_memories",
    label: "List Memories",
    description: "List all saved user memory categories and markdown notes.",
    parameters: Type.Object({}),
    async execute(_toolCallId, params, signal) {
      return callBridge("list_memories", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "upsert_memory",
    label: "Save Memory",
    description: "Create or replace the markdown note for a user memory category.",
    parameters: Type.Object({
      category: Type.String({ description: "Memory category name." }),
      content_md: Type.String({ description: "Updated markdown memory content." }),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("upsert_memory", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "clear_memory",
    label: "Clear Memory",
    description: "Clear the saved markdown note for a user memory category.",
    parameters: Type.Object({
      category: Type.String({ description: "Memory category to clear." }),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("clear_memory", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "list_triggers",
    label: "List Triggers",
    description: "List scheduled card reminders and triggers, optionally filtered by card.",
    parameters: Type.Object({
      card_id: Type.Optional(Type.String({ description: "Optional card ID filter." })),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("list_triggers", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "add_card_trigger",
    label: "Add Card Trigger",
    description: "Attach a time-based or checklist reminder trigger to a dashboard card.",
    parameters: Type.Object({
      card_id: Type.String({ description: "Card ID to attach the trigger to." }),
      label: Type.String({ description: "Short human label for the reminder." }),
      trigger_kind: StringEnum(["time_of_day", "interval", "unchecked_by"] as const, {
        description: "Schedule kind for the reminder.",
      }),
      time_hhmm: Type.Optional(
        Type.String({ description: "Local 24-hour time in HH:MM format." }),
      ),
      interval_minutes: Type.Optional(
        Type.Number({ description: "Repeat interval in minutes." }),
      ),
      item_ref: Type.Optional(
        Type.String({ description: "Checklist item text or ID for unchecked_by triggers." }),
      ),
      importance: Type.Optional(
        StringEnum(["low", "normal", "high"] as const, {
          description: "Reminder priority level.",
        }),
      ),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("add_card_trigger", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "update_card_trigger",
    label: "Update Card Trigger",
    description: "Update an existing card reminder trigger.",
    parameters: Type.Object({
      trigger_id: Type.String({ description: "ID of the trigger to update." }),
      label: Type.Optional(Type.String({ description: "Updated reminder label." })),
      enabled: Type.Optional(Type.Boolean({ description: "Whether the trigger is enabled." })),
      importance: Type.Optional(
        StringEnum(["low", "normal", "high"] as const, {
          description: "Updated reminder priority level.",
        }),
      ),
      time_hhmm: Type.Optional(
        Type.String({ description: "Updated 24-hour time in HH:MM format." }),
      ),
      interval_minutes: Type.Optional(
        Type.Number({ description: "Updated repeat interval in minutes." }),
      ),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("update_card_trigger", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "delete_card_trigger",
    label: "Delete Card Trigger",
    description: "Delete a card reminder trigger.",
    parameters: Type.Object({
      trigger_id: Type.String({ description: "ID of the trigger to delete." }),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("delete_card_trigger", params as Record<string, unknown>, signal);
    },
  });

  pi.registerTool({
    name: "set_companion_mood",
    label: "Set Companion Mood",
    description: "Update the companion's displayed mood and optional perch location.",
    parameters: Type.Object({
      mood: StringEnum(
        ["idle", "happy", "alert", "thinking", "watching_city", "sleeping"] as const,
        { description: "Companion mood state to display." },
      ),
      perch: Type.Optional(
        StringEnum(["skyline_ledge", "cozy_corner", "card_edge"] as const, {
          description: "Optional perch target for the companion.",
        }),
      ),
    }),
    async execute(_toolCallId, params, signal) {
      return callBridge("set_companion_mood", params as Record<string, unknown>, signal);
    },
  });

  if (webSearchEnabled) {
    pi.registerTool({
      name: "web_search",
      label: "Web Search",
      description: "Search the web for up-to-date facts and external information.",
      parameters: Type.Object({
        query: Type.String({ description: "Search query to look up." }),
      }),
      async execute(_toolCallId, params, signal) {
        return callBridge("web_search", params as Record<string, unknown>, signal);
      },
    });
  }
}
