export type LiveEventName =
  | "dashboard_updated"
  | "companion_mood"
  | "trigger_fired"
  | "companion_nudge"
  | "preferences_updated"
  | "message"
  | (string & {});

export interface LiveEvent {
  event: LiveEventName;
  data: Record<string, unknown>;
}

const SUBSCRIBED_EVENT_NAMES: readonly LiveEventName[] = [
  "dashboard_updated",
  "companion_mood",
  "trigger_fired",
  "companion_nudge",
  "preferences_updated",
];

function parseEventPayload(raw: string): Record<string, unknown> {
  if (!raw) {
    return {};
  }
  try {
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>;
    }
    return { value: parsed };
  } catch {
    return { raw };
  }
}

export function subscribeLiveEvents(
  onEvent: (event: LiveEvent) => void,
  onError?: (event: Event) => void,
): () => void {
  const source = new EventSource("/api/events/stream", { withCredentials: true });
  const listeners: Array<{ name: string; listener: EventListener }> = [];

  const handleNamedEvent = (name: LiveEventName): EventListener => {
    return (event: Event) => {
      if (!(event instanceof MessageEvent)) {
        return;
      }
      const rawData = typeof event.data === "string" ? event.data : "";
      onEvent({
        event: name,
        data: parseEventPayload(rawData),
      });
    };
  };

  for (const name of SUBSCRIBED_EVENT_NAMES) {
    const listener = handleNamedEvent(name);
    source.addEventListener(name, listener);
    listeners.push({ name, listener });
  }

  const defaultMessageListener = handleNamedEvent("message");
  source.addEventListener("message", defaultMessageListener);
  listeners.push({ name: "message", listener: defaultMessageListener });

  if (onError) {
    source.addEventListener("error", onError);
  }

  return () => {
    for (const { name, listener } of listeners) {
      source.removeEventListener(name, listener);
    }
    if (onError) {
      source.removeEventListener("error", onError);
    }
    source.close();
  };
}
