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
) -> str:
    surface_guidance = (
        "The user is messaging from the compact Dashboard SpeechBox. "
        "Keep replies brief (1 to 3 sentences) and scannable."
        if surface == "speech_box"
        else "The user is in the full Chat page. "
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

    sections = [
        companion.personality_md.strip(),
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
