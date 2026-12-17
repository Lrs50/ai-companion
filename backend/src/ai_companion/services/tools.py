from collections.abc import Awaitable, Callable
from datetime import datetime

from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError

from ai_companion.domain.actions import ActionType, CompanionAction
from ai_companion.domain.agent import ToolExecutionResult, WebSearcher
from ai_companion.domain.companion import CompanionMood
from ai_companion.domain.dashboard import DashboardCard, DashboardRepository
from ai_companion.domain.errors import DomainError, NotFoundError, ValidationError
from ai_companion.domain.memory import MemoryRepository
from ai_companion.domain.triggers import TriggerRepository
from ai_companion.services.actions import CompanionActionService
from ai_companion.services.automations import AutomationService
from ai_companion.services.extensions import ExtensionService
from ai_companion.services.tool_schemas import get_core_tool_schemas

_MOOD_ADAPTER: TypeAdapter[CompanionMood] = TypeAdapter(CompanionMood)

_TOOL_TO_ACTION: dict[str, ActionType] = {
    "create_space": "create_space",
    "rename_space": "rename_space",
    "delete_space": "delete_space",
    "create_card": "create_card",
    "update_card": "update_card",
    "move_card": "move_card",
    "delete_card": "delete_card",
    "add_checklist_item": "add_checklist_item",
    "toggle_checklist_item": "toggle_checklist_item",
    "upsert_memory": "upsert_memory",
    "clear_memory": "clear_memory",
    "add_card_trigger": "add_trigger",
    "update_card_trigger": "update_trigger",
    "delete_card_trigger": "delete_trigger",
}

_TOOL_BADGE_LABELS: dict[str, str] = {
    "list_spaces": "Checked your dashboard",
    "list_cards": "Checked your dashboard",
    "create_space": "Updated workspaces",
    "rename_space": "Updated workspaces",
    "delete_space": "Proposed workspace change",
    "create_card": "Updated your dashboard",
    "update_card": "Updated your dashboard",
    "move_card": "Updated your dashboard",
    "delete_card": "Proposed card removal",
    "add_checklist_item": "Updated a checklist",
    "toggle_checklist_item": "Updated a checklist",
    "list_memories": "Checked memory",
    "upsert_memory": "Updated memory",
    "clear_memory": "Proposed memory change",
    "list_triggers": "Checked reminders",
    "add_card_trigger": "Updated reminders",
    "update_card_trigger": "Updated reminders",
    "delete_card_trigger": "Updated reminders",
    "list_automations": "Checked automations",
    "create_automation": "Created an automation",
    "delete_automation": "Removed an automation",
    "web_search": "Checked the web",
}

__all__ = ["CompanionToolExecutor", "get_core_tool_schemas"]


class CompanionToolExecutor:
    def __init__(
        self,
        *,
        user_id: str,
        thread_id: str,
        now: datetime,
        dashboard_repo: DashboardRepository,
        memory_repo: MemoryRepository,
        trigger_repo: TriggerRepository,
        action_service: CompanionActionService,
        web_searcher: WebSearcher | None = None,
        web_search_enabled: bool = True,
        extension_service: ExtensionService | None = None,
        automation_service: AutomationService | None = None,
        commit_fn: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._user_id = user_id
        self._thread_id = thread_id
        self._now = now
        self._dashboard_repo = dashboard_repo
        self._memory_repo = memory_repo
        self._trigger_repo = trigger_repo
        self._action_service = action_service
        self._web_searcher = web_searcher
        self._web_search_enabled = web_search_enabled
        self._extension_service = extension_service
        self._automation_service = automation_service
        self._commit_fn = commit_fn

        self.created_actions: list[CompanionAction] = []
        self.tool_badges: list[str] = []
        self.dashboard_mutated: bool = False
        self.latest_mood: CompanionMood | None = None
        self.latest_perch: str | None = None

    def _record_badge(self, tool_name: str) -> None:
        label = _TOOL_BADGE_LABELS.get(tool_name)
        if label and label not in self.tool_badges:
            self.tool_badges.append(label)

    async def execute_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        try:
            result = await self._dispatch(tool_name=tool_name, arguments=arguments)
            if self._commit_fn is not None and not tool_name.startswith("ext_"):
                await self._commit_fn()
            return result
        except DomainError as exc:
            return ToolExecutionResult(ok=False, summary=exc.message)

    async def _dispatch(
        self,
        *,
        tool_name: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        if tool_name == "list_spaces":
            spaces = await self._dashboard_repo.list_spaces(self._user_id)
            self._record_badge(tool_name)
            return ToolExecutionResult(
                ok=True,
                summary=f"Found {len(spaces)} workspace(s).",
                data={"spaces": [space.model_dump(mode="json") for space in spaces]},
            )

        if tool_name == "list_cards":
            raw_space_id = arguments.get("space_id")
            cards: list[DashboardCard] = []
            if isinstance(raw_space_id, str) and raw_space_id.strip():
                space_id = raw_space_id.strip()
                space = await self._dashboard_repo.get_space(self._user_id, space_id)
                if space is None:
                    raise NotFoundError("Workspace not found.")
                cards = await self._dashboard_repo.list_cards(
                    user_id=self._user_id,
                    space_id=space.id,
                )
            else:
                spaces = await self._dashboard_repo.list_spaces(self._user_id)
                for space in spaces:
                    space_cards = await self._dashboard_repo.list_cards(
                        user_id=self._user_id,
                        space_id=space.id,
                    )
                    cards.extend(space_cards)
            self._record_badge(tool_name)
            return ToolExecutionResult(
                ok=True,
                summary=f"Found {len(cards)} card(s).",
                data={"cards": [card.model_dump(mode="json") for card in cards]},
            )

        if tool_name == "list_memories":
            memories = await self._memory_repo.list_memories(self._user_id)
            self._record_badge(tool_name)
            return ToolExecutionResult(
                ok=True,
                summary=f"Found {len(memories)} memory category(ies).",
                data={"memories": [memory.model_dump(mode="json") for memory in memories]},
            )

        if tool_name == "list_triggers":
            raw_card_id = arguments.get("card_id")
            if isinstance(raw_card_id, str) and raw_card_id.strip():
                card_id = raw_card_id.strip()
                card = await self._dashboard_repo.get_card(
                    user_id=self._user_id,
                    card_id=card_id,
                )
                if card is None:
                    raise NotFoundError("Card not found.")
                triggers = await self._trigger_repo.list_triggers_for_card(
                    user_id=self._user_id,
                    card_id=card.id,
                )
            else:
                triggers = await self._trigger_repo.list_triggers_for_user(user_id=self._user_id)
            self._record_badge(tool_name)
            return ToolExecutionResult(
                ok=True,
                summary=f"Found {len(triggers)} reminder(s).",
                data={"triggers": [trigger.model_dump(mode="json") for trigger in triggers]},
            )

        if tool_name == "set_companion_mood":
            raw_mood = arguments.get("mood")
            try:
                mood = _MOOD_ADAPTER.validate_python(raw_mood)
            except PydanticValidationError as exc:
                raise ValidationError(
                    "Invalid mood. Expected one of: idle, happy, alert, thinking, "
                    "watching_city, sleeping, talking."
                ) from exc
            raw_perch = arguments.get("perch")
            if raw_perch is not None and not isinstance(raw_perch, str):
                raise ValidationError("Parameter 'perch' must be a string.")
            perch = raw_perch.strip() if isinstance(raw_perch, str) and raw_perch.strip() else None
            self.latest_mood = mood
            if perch is not None:
                self.latest_perch = perch
            return ToolExecutionResult(
                ok=True,
                summary=f"Companion mood set to {mood}.",
                data={"mood": mood, "perch": self.latest_perch},
            )

        if tool_name == "list_automations":
            if self._automation_service is None:
                return ToolExecutionResult(ok=False, summary="Automations are unavailable.")
            rules = await self._automation_service.list_rules(user_id=self._user_id)
            self._record_badge(tool_name)
            return ToolExecutionResult(
                ok=True,
                summary=f"Found {len(rules)} automation rule(s).",
                data={"automations": [rule.model_dump(mode="json") for rule in rules]},
            )

        if tool_name == "create_automation":
            if self._automation_service is None:
                return ToolExecutionResult(ok=False, summary="Automations are unavailable.")
            rule = await self._automation_service.create_rule(
                user_id=self._user_id,
                name=str(arguments.get("name") or ""),
                event_source=str(arguments.get("event_source") or ""),
                event_type=str(arguments.get("event_type") or ""),
                instruction=str(arguments.get("instruction") or ""),
                now=self._now,
            )
            self._record_badge(tool_name)
            return ToolExecutionResult(
                ok=True,
                summary=(
                    f'Created automation "{rule.name}" (on {rule.event_source}.{rule.event_type}).'
                ),
                data={"automation": rule.model_dump(mode="json")},
            )

        if tool_name == "delete_automation":
            if self._automation_service is None:
                return ToolExecutionResult(ok=False, summary="Automations are unavailable.")
            rule_id = str(arguments.get("automation_id") or "").strip()
            await self._automation_service.delete_rule(user_id=self._user_id, rule_id=rule_id)
            self._record_badge(tool_name)
            return ToolExecutionResult(ok=True, summary="Deleted automation rule.")

        if tool_name == "web_search":
            if not self._web_search_enabled or self._web_searcher is None:
                return ToolExecutionResult(
                    ok=False,
                    summary="Web search is turned off for this turn.",
                )
            raw_query = arguments.get("query")
            if not isinstance(raw_query, str) or not raw_query.strip():
                raise ValidationError("Parameter 'query' must be a non-empty string.")
            result = await self._web_searcher.search(query=raw_query.strip())
            self._record_badge(tool_name)
            return ToolExecutionResult(
                ok=True,
                summary=result.answer,
                data={"answer": result.answer, "sources": result.sources},
            )

        action_type = _TOOL_TO_ACTION.get(tool_name)
        if action_type is not None:
            action = await self._action_service.execute_or_stage(
                user_id=self._user_id,
                thread_id=self._thread_id,
                action_type=action_type,
                params=arguments,
                now=self._now,
            )
            self.created_actions.append(action)
            self._record_badge(tool_name)
            if action.status == "applied":
                self.dashboard_mutated = True

            result_data: dict[str, object] = {
                "action_id": action.id,
                "action_type": action.action_type,
                "status": action.status,
                "is_destructive": action.is_destructive,
                "summary": action.summary,
            }
            for key in ("space_id", "card_id", "trigger_id", "item_id", "category"):
                if key in action.undo_snapshot:
                    result_data[key] = action.undo_snapshot[key]
                elif key in action.params:
                    result_data[key] = action.params[key]

            summary = (
                f"Pending user confirmation: {action.summary}"
                if action.status == "pending"
                else action.summary
            )
            return ToolExecutionResult(ok=True, summary=summary, data=result_data)

        if self._extension_service is not None:
            ext_outcome = await self._extension_service.execute_agent_tool(
                user_id=self._user_id,
                tool_name=tool_name,
                arguments=arguments,
                now=self._now,
            )
            if ext_outcome is not None:
                ext_name, ext_result = ext_outcome
                badge = f"Checked {ext_name}"
                if badge not in self.tool_badges:
                    self.tool_badges.append(badge)
                if ext_result.ok:
                    self.dashboard_mutated = True
                return ext_result

        return ToolExecutionResult(ok=False, summary=f"Unknown tool '{tool_name}'.")
