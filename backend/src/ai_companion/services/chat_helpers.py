from typing import Literal

from pydantic import BaseModel

from ai_companion.domain.agent import ToolExecutionResult
from ai_companion.domain.chat import ChatTurnResponse
from ai_companion.domain.companion import CompanionMood, CompanionProfile
from ai_companion.domain.dashboard import DashboardRepository
from ai_companion.domain.triggers import CardTrigger, TriggerRepository

ChatStreamEventType = Literal[
    "thinking_start",
    "thinking_end",
    "token",
    "tool_start",
    "tool_end",
    "companion_signal",
    "done",
    "error",
]


class ChatStreamEvent(BaseModel):
    type: ChatStreamEventType
    text: str = ""
    tool_name: str | None = None
    tool_label: str | None = None
    mood: CompanionMood | None = None
    perch: str | None = None
    error: str | None = None
    turn: ChatTurnResponse | None = None
    dashboard_mutated: bool = False


class _NoopToolExecutor:
    async def execute_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        return ToolExecutionResult(
            ok=False,
            summary=f"Tool '{tool_name}' is not available in this context.",
        )


def _default_companion_profile() -> CompanionProfile:
    return CompanionProfile(
        id="default",
        name="Companion",
        personality_md=(
            "You are a calm, observant desktop companion helping the user manage their "
            "workspace. Be warm, concise, and helpful."
        ),
        asset_base_url="/api/companions/nebi/assets",
        manifest_json={},
    )


def _auto_thread_title(content: str) -> str:
    collapsed = " ".join(content.split())
    if len(collapsed) <= 48:
        return collapsed or "New Talk"
    trimmed = collapsed[:48].rsplit(" ", 1)[0].strip()
    if not trimmed:
        trimmed = collapsed[:45].strip()
    return f"{trimmed}..."


def _truncate_preview(text: str, limit: int = 120) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return f"{collapsed[:limit].rstrip()}..."


def _format_trigger_summary(trigger: CardTrigger) -> str:
    status = "on" if trigger.enabled else "off"
    if trigger.trigger_kind == "interval":
        when = f"every {trigger.schedule.interval_minutes}m"
    else:
        when = f"{trigger.trigger_kind} at {trigger.schedule.time_hhmm}"
    return f"[{trigger.id}] {trigger.label} ({when}, {trigger.importance}, {status})"


async def build_dashboard_summary(
    *,
    dashboard_repo: DashboardRepository | None,
    trigger_repo: TriggerRepository | None,
    user_id: str,
) -> str:
    if dashboard_repo is None:
        return ""
    spaces = await dashboard_repo.list_spaces(user_id)
    if not spaces:
        return "No workspaces yet."

    triggers_by_card: dict[str, list[CardTrigger]] = {}
    if trigger_repo is not None:
        all_triggers = await trigger_repo.list_triggers_for_user(user_id=user_id)
        for trigger in all_triggers:
            triggers_by_card.setdefault(trigger.card_id, []).append(trigger)

    lines: list[str] = []
    for space in spaces:
        lines.append(f'- Workspace "{space.name}" (space_id={space.id})')
        cards = await dashboard_repo.list_cards(user_id=user_id, space_id=space.id)
        if not cards:
            lines.append("  - No cards")
            continue
        for card in cards:
            title = card.config.title or card.widget_id
            header = (
                f'  - Card "{title}" (card_id={card.id}, widget={card.widget_id}, '
                f"pos={card.x},{card.y} size={card.w}x{card.h})"
            )
            lines.append(header)
            if card.widget_id == "core.note" and card.config.content:
                lines.append(f"    content: {_truncate_preview(card.config.content)}")
            elif card.widget_id == "core.checklist":
                items = card.config.items or []
                for item in items[:12]:
                    mark = "x" if item.done else " "
                    lines.append(f"    - [{mark}] {item.text} (item_id={item.id})")
                if len(items) > 12:
                    lines.append(f"    - ... ({len(items) - 12} more items)")
            elif card.widget_id == "core.memory" and card.config.category:
                lines.append(f"    memory_category: {card.config.category}")

            card_triggers = triggers_by_card.get(card.id, [])
            for trigger in card_triggers:
                lines.append(f"    reminder: {_format_trigger_summary(trigger)}")

    return "\n".join(lines)
