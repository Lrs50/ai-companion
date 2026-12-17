from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel

from ai_companion.domain.memory import UserMemory

CompanionMood = Literal[
    "idle",
    "happy",
    "alert",
    "thinking",
    "watching_city",
    "sleeping",
    "talking",
]

ThinkingEffort = Literal["off", "low", "medium"]

_COMPLEXITY_KEYWORDS: tuple[str, ...] = (
    "compare",
    "plan",
    "analyze",
    "debug",
    "strategy",
    "pros and cons",
    "explain why",
    "step by step",
    "refactor",
    "architecture",
    "review",
)


def choose_thinking_level(
    *,
    surface: Literal["speech_box", "chat_page"],
    message: str,
    has_images: bool,
    think_deeper: bool,
) -> ThinkingEffort:
    if think_deeper:
        return "medium"

    stripped = message.strip()
    lowered = stripped.lower()
    has_complexity_signal = "\n" in stripped or any(
        keyword in lowered for keyword in _COMPLEXITY_KEYWORDS
    )

    if surface == "speech_box":
        if has_images or len(stripped) >= 180 or has_complexity_signal:
            return "low"
        return "off"

    if (
        len(stripped) >= 320
        or (has_images and len(stripped) >= 120)
        or (has_complexity_signal and len(stripped) >= 120)
    ):
        return "medium"
    return "low"


class CompanionSummary(BaseModel):
    id: str
    name: str
    asset_base_url: str


class CompanionProfile(BaseModel):
    id: str
    name: str
    personality_md: str
    asset_base_url: str
    manifest_json: dict[str, object]


class CompanionCatalog(Protocol):
    def list_companions(self) -> list[CompanionSummary]: ...
    def get_companion(self, companion_id: str) -> CompanionProfile | None: ...
    def resolve_asset_path(self, companion_id: str, relative_path: str) -> str | None: ...


def build_companion_system_prompt(
    *,
    companion: CompanionProfile,
    display_name: str,
    memories: list[UserMemory],
    spaces_summary: str,
    now: datetime,
    surface: Literal["speech_box", "chat_page"],
    web_search_enabled: bool,
    extension_summaries: list[tuple[str, str]] | None = None,
    extension_events: list[tuple[str, list[str]]] | None = None,
) -> str:
    surface_guidance = (
        "The user is messaging from the compact Dashboard SpeechBox. "
        "Keep replies brief (1 to 3 short sentences) and scannable. "
        "Avoid long multi-point lists; if a question needs a fuller breakdown, "
        "give the short takeaway and mention they can dock the side panel or open full chat."
        if surface == "speech_box"
        else "The user is in the full Chat page or docked Dashboard panel. "
        "Provide thorough, well-structured answers when helpful."
    )
    web_guidance = (
        "Web search is enabled when you need up-to-date facts or external information."
        if web_search_enabled
        else "Web search is disabled for this turn; rely on conversation context and saved data."
    )

    memory_lines = [
        f"### {memory.category}\n{memory.content_md.strip()}"
        for memory in memories
        if memory.content_md.strip()
    ]
    memories_section = "\n\n".join(memory_lines) if memory_lines else "No saved memories yet."
    spaces_section = spaces_summary.strip() or "No spaces or cards yet."

    format_rule = (
        "- Reply in plain text only: no *italics*, **bold**, headings, or markdown bullets."
        if surface == "speech_box"
        else (
            "- Use light markdown only when structure genuinely helps "
            "(code, real steps, or tables)."
        )
    )
    natural_writing_section = (
        "## Natural Writing\n"
        "- Write like a real person talking directly, rather than a chatbot or "
        "encyclopedia entry with a quip bolted on.\n"
        "- Do not use em dashes (—) or double-dash (--) asides; use commas, "
        "periods, or shorter sentences instead.\n"
        '- Avoid forced three-item lists, "not X, but Y" contrasts, staged openers '
        '("Honestly,", "Here\'s the thing,", "Let\'s dive in"), inflated adjectives, '
        "and tacked-on dramatic one-line closers.\n"
        "- Vary sentence length naturally and skip re-explaining context the user already gave.\n"
        f"{format_rule}"
    )
    tool_safety_section = (
        "## Tool Use & Safety\n"
        "- When a connected extension tool can fulfill what the user asked (creating tabs, "
        "writing rows, updating records, etc.), use the tool directly instead of asking the "
        "user to do it manually.\n"
        "- When the user asks for an automatic 'when X happens, do Y' workflow, create a real "
        "rule with create_automation using an available event_source and event_type from the "
        "Automation Events section below instead of only saving a passive memory note.\n"
        "- Before any destructive, irreversible, or overwriting action (such as deleting a tab, "
        "clearing data, or overwriting existing cells/formulas), clearly present what will "
        "change and wait for the user's explicit confirmation."
    )

    sections = [
        companion.personality_md.strip(),
        natural_writing_section,
        tool_safety_section,
        (
            "## Current Context\n"
            f"- Companion: {companion.name}\n"
            f"- User: {display_name}\n"
            f"- Current timestamp: {now.isoformat()}\n"
            f"- Surface: {surface}\n"
            f"- {surface_guidance}\n"
            f"- {web_guidance}"
        ),
        f"## Dashboard Overview\n{spaces_section}",
        f"## Saved User Memories\n{memories_section}",
    ]
    if extension_summaries:
        ext_lines = [
            f"### {ext_id}\n{summary.strip()}"
            for ext_id, summary in extension_summaries
            if summary.strip()
        ]
        if ext_lines:
            sections.append("## Connected Extensions\n" + "\n\n".join(ext_lines))
    if extension_events:
        event_lines = [
            f"- {ext_id}: {', '.join(events)}" for ext_id, events in extension_events if events
        ]
        if event_lines:
            sections.append("## Automation Events\n" + "\n".join(event_lines))
    return "\n\n".join(part for part in sections if part)


def should_suggest_full_chat(
    *,
    surface: Literal["speech_box", "chat_page"],
    recent_user_turns: int,
    latest_user_message: str,
    reply_length: int,
) -> bool:
    if surface == "chat_page":
        return False
    return recent_user_turns >= 5 or len(latest_user_message) >= 240 or reply_length >= 420
