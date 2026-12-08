import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import type { TSchema } from "typebox";

interface BridgeResult {
  ok: boolean;
  summary: string;
  data?: Record<string, unknown>;
}

interface SystemPromptPayload {
  system_prompt?: string;
}

interface BridgeToolSchema {
  name: string;
  label: string;
  description: string;
  parameters: Record<string, unknown>;
}

interface ToolsPayload {
  tools?: BridgeToolSchema[];
}

export default async function companionToolsExtension(pi: ExtensionAPI) {
  const bridgeUrl = process.env.COMPANION_BRIDGE_URL ?? "";
  const bridgeToken = process.env.COMPANION_BRIDGE_TOKEN ?? "";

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

  if (!bridgeUrl) {
    return;
  }

  const toolsUrl = new URL("/tools", bridgeUrl).toString();
  const toolsResponse = await fetch(toolsUrl, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${bridgeToken}`,
    },
    signal: AbortSignal.timeout(5000),
  });
  if (!toolsResponse.ok) {
    throw new Error(`Failed to fetch companion tool schemas: HTTP ${toolsResponse.status}`);
  }

  const toolsPayload = (await toolsResponse.json()) as ToolsPayload;
  for (const tool of toolsPayload.tools ?? []) {
    pi.registerTool({
      name: tool.name,
      label: tool.label,
      description: tool.description,
      parameters: tool.parameters as unknown as TSchema,
      async execute(_toolCallId, params, signal) {
        return callBridge(tool.name, params as Record<string, unknown>, signal);
      },
    });
  }
}
