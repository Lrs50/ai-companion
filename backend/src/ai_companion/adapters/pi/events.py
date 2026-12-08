from ai_companion.domain.agent import AgentEvent, AgentTurnRequest
from ai_companion.domain.companion import CompanionMood

DIALOG_UI_METHODS = frozenset({"select", "confirm", "input", "editor"})

_TOOL_START_LABELS: dict[str, str] = {
    "list_spaces": "Checking spaces",
    "create_space": "Creating space",
    "rename_space": "Renaming space",
    "delete_space": "Removing space",
    "list_cards": "Checking dashboard",
    "create_card": "Adding card",
    "update_card": "Updating card",
    "move_card": "Moving card",
    "delete_card": "Removing card",
    "add_checklist_item": "Updating checklist",
    "toggle_checklist_item": "Updating checklist",
    "list_memories": "Checking memory",
    "upsert_memory": "Saving memory",
    "clear_memory": "Clearing memory",
    "list_triggers": "Checking reminders",
    "add_card_trigger": "Setting reminder",
    "update_card_trigger": "Updating reminder",
    "delete_card_trigger": "Removing reminder",
    "set_companion_mood": "Shifting mood",
    "web_search": "Checking the web",
}

_TOOL_END_LABELS: dict[str, str] = {
    "list_spaces": "Checked spaces",
    "create_space": "Created space",
    "rename_space": "Renamed space",
    "delete_space": "Removed space",
    "list_cards": "Checked dashboard",
    "create_card": "Added card",
    "update_card": "Updated card",
    "move_card": "Moved card",
    "delete_card": "Removed card",
    "add_checklist_item": "Updated checklist",
    "toggle_checklist_item": "Updated checklist",
    "list_memories": "Checked memory",
    "upsert_memory": "Saved memory",
    "clear_memory": "Cleared memory",
    "list_triggers": "Checked reminders",
    "add_card_trigger": "Set reminder",
    "update_card_trigger": "Updated reminder",
    "delete_card_trigger": "Removed reminder",
    "set_companion_mood": "Updated mood",
    "web_search": "Checked the web",
}


def human_label_for_tool(tool_name: str, *, completed: bool = False) -> str:
    labels = _TOOL_END_LABELS if completed else _TOOL_START_LABELS
    if tool_name in labels:
        return labels[tool_name]
    cleaned = tool_name.replace("_", " ").strip()
    if not cleaned:
        return "Finished action" if completed else "Working"
    return cleaned.capitalize()


def _parse_companion_mood(raw: object) -> CompanionMood | None:
    if raw == "idle":
        return "idle"
    if raw == "happy":
        return "happy"
    if raw == "alert":
        return "alert"
    if raw == "thinking":
        return "thinking"
    if raw == "watching_city":
        return "watching_city"
    if raw == "sleeping":
        return "sleeping"
    if raw == "talking":
        return "talking"
    return None


def as_str_dict(raw: object) -> dict[str, object]:
    if not isinstance(raw, dict):
        return {}
    result: dict[str, object] = {}
    for key, value in raw.items():
        if isinstance(key, str):
            result[key] = value
    return result


def extract_companion_signal(
    result: object,
    fallback_args: dict[str, object] | None,
) -> tuple[CompanionMood | None, str | None]:
    result_dict = as_str_dict(result)
    details = as_str_dict(result_dict.get("details"))
    data = as_str_dict(details.get("data"))

    mood: CompanionMood | None = None
    perch: str | None = None

    for candidate in (data, details, fallback_args or {}):
        if mood is None:
            mood = _parse_companion_mood(candidate.get("mood"))
        if perch is None:
            raw_perch = candidate.get("perch")
            if isinstance(raw_perch, str) and raw_perch.strip():
                perch = raw_perch.strip()

    return mood, perch


def extract_agent_end_error(payload: dict[str, object]) -> str | None:
    messages = payload.get("messages")
    if not isinstance(messages, list):
        return None
    for item in reversed(messages):
        message = as_str_dict(item)
        if message.get("role") != "assistant":
            continue
        if message.get("stopReason") == "error":
            err = message.get("errorMessage")
            if isinstance(err, str) and err.strip():
                return err.strip()
            return "The model returned an error."
    return None


def format_prompt_message(request: AgentTurnRequest) -> str:
    if not request.history:
        return request.user_message

    lines = ["Recent conversation:"]
    for item in request.history:
        speaker = "User" if item.role == "user" else "Assistant"
        lines.append(f"{speaker}: {item.content}")
    lines.append("")
    lines.append("Current user message:")
    lines.append(request.user_message)
    return "\n".join(lines)


def parse_message_update_event(event: dict[str, object]) -> AgentEvent | None:
    assistant_event = as_str_dict(event.get("assistantMessageEvent"))
    delta_type = assistant_event.get("type")
    if delta_type == "text_delta":
        delta = assistant_event.get("delta")
        if isinstance(delta, str) and delta:
            return AgentEvent(type="token", text=delta)
        return None
    if delta_type == "thinking_start":
        return AgentEvent(type="thinking_start")
    if delta_type == "thinking_end":
        return AgentEvent(type="thinking_end")
    if delta_type == "error":
        err_obj = as_str_dict(assistant_event.get("error"))
        raw_err_msg = err_obj.get("errorMessage") or assistant_event.get("reason")
        err_text = (
            raw_err_msg.strip()
            if isinstance(raw_err_msg, str) and raw_err_msg.strip()
            else "The companion ran into a model error."
        )
        return AgentEvent(type="error", error=err_text)
    return None
