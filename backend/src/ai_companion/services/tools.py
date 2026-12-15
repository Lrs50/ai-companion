from datetime import datetime

from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError

from ai_companion.domain.actions import ActionType, CompanionAction
from ai_companion.domain.agent import ToolExecutionResult, ToolSchema, WebSearcher
from ai_companion.domain.companion import CompanionMood
from ai_companion.domain.dashboard import DashboardCard, DashboardRepository
from ai_companion.domain.errors import DomainError, NotFoundError, ValidationError
from ai_companion.domain.memory import MemoryRepository
from ai_companion.domain.triggers import TriggerRepository
from ai_companion.services.actions import CompanionActionService
from ai_companion.services.extensions import ExtensionService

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
    "web_search": "Checked the web",
}


def _object_schema(
    properties: dict[str, dict[str, object]],
    *,
    required: list[str] | None = None,
) -> dict[str, object]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def get_core_tool_schemas(*, web_search_enabled: bool = True) -> list[ToolSchema]:
    schemas: list[ToolSchema] = [
        ToolSchema(
            name="list_spaces",
            label="List Spaces",
            description="List all dashboard spaces owned by the user.",
            parameters=_object_schema({}),
        ),
        ToolSchema(
            name="create_space",
            label="Create Space",
            description="Create a new dashboard space.",
            parameters=_object_schema(
                {
                    "name": {
                        "type": "string",
                        "description": "Display name for the new space.",
                    },
                },
                required=["name"],
            ),
        ),
        ToolSchema(
            name="rename_space",
            label="Rename Space",
            description="Rename an existing dashboard space.",
            parameters=_object_schema(
                {
                    "space_id": {
                        "type": "string",
                        "description": "ID of the space to rename.",
                    },
                    "name": {
                        "type": "string",
                        "description": "New display name for the space.",
                    },
                },
                required=["space_id", "name"],
            ),
        ),
        ToolSchema(
            name="delete_space",
            label="Delete Space",
            description="Delete a dashboard space and its cards.",
            parameters=_object_schema(
                {
                    "space_id": {
                        "type": "string",
                        "description": "ID of the space to delete.",
                    },
                },
                required=["space_id"],
            ),
        ),
        ToolSchema(
            name="list_cards",
            label="List Cards",
            description="List dashboard cards, optionally filtered to one space.",
            parameters=_object_schema(
                {
                    "space_id": {
                        "type": "string",
                        "description": "Optional space ID to filter cards.",
                    },
                },
            ),
        ),
        ToolSchema(
            name="create_card",
            label="Create Card",
            description="Create a note, checklist, or memory card inside a dashboard space.",
            parameters=_object_schema(
                {
                    "space_id": {
                        "type": "string",
                        "description": "Target dashboard space ID.",
                    },
                    "widget_id": {
                        "type": "string",
                        "enum": ["core.note", "core.checklist", "core.memory"],
                        "description": "Card widget type.",
                    },
                    "title": {
                        "type": "string",
                        "description": "Card title.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Markdown body for note cards.",
                    },
                    "items": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Initial checklist item labels.",
                    },
                    "category": {
                        "type": "string",
                        "description": "Memory category for memory cards.",
                    },
                    "x": {
                        "type": "integer",
                        "description": "Optional grid column position.",
                    },
                    "y": {
                        "type": "integer",
                        "description": "Optional grid row position.",
                    },
                    "w": {
                        "type": "integer",
                        "description": "Optional grid width.",
                    },
                    "h": {
                        "type": "integer",
                        "description": "Optional grid height.",
                    },
                },
                required=["space_id", "widget_id"],
            ),
        ),
        ToolSchema(
            name="update_card",
            label="Update Card",
            description=(
                "Update the title, content, checklist items, or memory category "
                "of an existing card."
            ),
            parameters=_object_schema(
                {
                    "card_id": {
                        "type": "string",
                        "description": "ID of the card to update.",
                    },
                    "title": {
                        "type": "string",
                        "description": "Updated card title.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Updated markdown content.",
                    },
                    "items": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Replacement checklist item labels.",
                    },
                    "category": {
                        "type": "string",
                        "description": "Updated memory category.",
                    },
                    "x": {
                        "type": "integer",
                        "description": "Updated grid column position.",
                    },
                    "y": {
                        "type": "integer",
                        "description": "Updated grid row position.",
                    },
                    "w": {
                        "type": "integer",
                        "description": "Updated grid width.",
                    },
                    "h": {
                        "type": "integer",
                        "description": "Updated grid height.",
                    },
                },
                required=["card_id"],
            ),
        ),
        ToolSchema(
            name="move_card",
            label="Move Card",
            description="Move or resize a dashboard card on the grid, or move it to another space.",
            parameters=_object_schema(
                {
                    "card_id": {
                        "type": "string",
                        "description": "ID of the card to move.",
                    },
                    "target_space_id": {
                        "type": "string",
                        "description": "Optional destination workspace ID.",
                    },
                    "x": {
                        "type": "integer",
                        "description": "Target grid column position.",
                    },
                    "y": {
                        "type": "integer",
                        "description": "Target grid row position.",
                    },
                    "w": {
                        "type": "integer",
                        "description": "Optional grid width.",
                    },
                    "h": {
                        "type": "integer",
                        "description": "Optional grid height.",
                    },
                },
                required=["card_id"],
            ),
        ),
        ToolSchema(
            name="delete_card",
            label="Delete Card",
            description="Delete a dashboard card.",
            parameters=_object_schema(
                {
                    "card_id": {
                        "type": "string",
                        "description": "ID of the card to delete.",
                    },
                },
                required=["card_id"],
            ),
        ),
        ToolSchema(
            name="add_checklist_item",
            label="Add Checklist Item",
            description="Append a new item to a checklist card.",
            parameters=_object_schema(
                {
                    "card_id": {
                        "type": "string",
                        "description": "ID of the checklist card.",
                    },
                    "text": {
                        "type": "string",
                        "description": "Text for the new checklist item.",
                    },
                    "done": {
                        "type": "boolean",
                        "description": "Optional initial checked state.",
                    },
                },
                required=["card_id", "text"],
            ),
        ),
        ToolSchema(
            name="toggle_checklist_item",
            label="Toggle Checklist Item",
            description="Check, uncheck, or toggle an item in a checklist card.",
            parameters=_object_schema(
                {
                    "card_id": {
                        "type": "string",
                        "description": "ID of the checklist card.",
                    },
                    "item_id": {
                        "type": "string",
                        "description": "Exact checklist item ID.",
                    },
                    "item_text": {
                        "type": "string",
                        "description": "Item label to match when item_id is not known.",
                    },
                    "done": {
                        "type": "boolean",
                        "description": "Explicit done state; omit to toggle.",
                    },
                },
                required=["card_id"],
            ),
        ),
        ToolSchema(
            name="list_memories",
            label="List Memories",
            description="List all saved user memory categories and markdown notes.",
            parameters=_object_schema({}),
        ),
        ToolSchema(
            name="upsert_memory",
            label="Save Memory",
            description="Create or replace the markdown note for a user memory category.",
            parameters=_object_schema(
                {
                    "category": {
                        "type": "string",
                        "description": "Memory category name.",
                    },
                    "content_md": {
                        "type": "string",
                        "description": "Updated markdown memory content.",
                    },
                },
                required=["category", "content_md"],
            ),
        ),
        ToolSchema(
            name="clear_memory",
            label="Clear Memory",
            description="Clear the saved markdown note for a user memory category.",
            parameters=_object_schema(
                {
                    "category": {
                        "type": "string",
                        "description": "Memory category to clear.",
                    },
                },
                required=["category"],
            ),
        ),
        ToolSchema(
            name="list_triggers",
            label="List Triggers",
            description="List scheduled card reminders and triggers, optionally filtered by card.",
            parameters=_object_schema(
                {
                    "card_id": {
                        "type": "string",
                        "description": "Optional card ID filter.",
                    },
                },
            ),
        ),
        ToolSchema(
            name="add_card_trigger",
            label="Add Card Trigger",
            description="Attach a time-based or checklist reminder trigger to a dashboard card.",
            parameters=_object_schema(
                {
                    "card_id": {
                        "type": "string",
                        "description": "Card ID to attach the trigger to.",
                    },
                    "label": {
                        "type": "string",
                        "description": "Short human label for the reminder.",
                    },
                    "trigger_kind": {
                        "type": "string",
                        "enum": ["time_of_day", "interval", "unchecked_by"],
                        "description": "Schedule kind for the reminder.",
                    },
                    "time_hhmm": {
                        "type": "string",
                        "description": "Local 24-hour time in HH:MM format.",
                    },
                    "interval_minutes": {
                        "type": "integer",
                        "description": "Repeat interval in minutes (15 to 1440).",
                    },
                    "days_of_week": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Optional days of week as integers from 0 (Mon) to 6 (Sun).",
                    },
                    "item_ref": {
                        "type": "string",
                        "description": "Checklist item text or ID for unchecked_by triggers.",
                    },
                    "importance": {
                        "type": "string",
                        "enum": ["low", "normal", "high"],
                        "description": "Reminder priority level.",
                    },
                    "enabled": {
                        "type": "boolean",
                        "description": "Whether the trigger starts enabled.",
                    },
                },
                required=["card_id", "label", "trigger_kind"],
            ),
        ),
        ToolSchema(
            name="update_card_trigger",
            label="Update Card Trigger",
            description="Update an existing card reminder trigger.",
            parameters=_object_schema(
                {
                    "trigger_id": {
                        "type": "string",
                        "description": "ID of the trigger to update.",
                    },
                    "label": {
                        "type": "string",
                        "description": "Updated reminder label.",
                    },
                    "trigger_kind": {
                        "type": "string",
                        "enum": ["time_of_day", "interval", "unchecked_by"],
                        "description": "Updated schedule kind for the reminder.",
                    },
                    "time_hhmm": {
                        "type": "string",
                        "description": "Updated 24-hour time in HH:MM format.",
                    },
                    "interval_minutes": {
                        "type": "integer",
                        "description": "Updated repeat interval in minutes (15 to 1440).",
                    },
                    "days_of_week": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Updated days of week from 0 (Mon) to 6 (Sun).",
                    },
                    "item_ref": {
                        "type": "string",
                        "description": (
                            "Updated checklist item text or ID for unchecked_by triggers."
                        ),
                    },
                    "importance": {
                        "type": "string",
                        "enum": ["low", "normal", "high"],
                        "description": "Updated reminder priority level.",
                    },
                    "enabled": {
                        "type": "boolean",
                        "description": "Whether the trigger is enabled.",
                    },
                },
                required=["trigger_id"],
            ),
        ),
        ToolSchema(
            name="delete_card_trigger",
            label="Delete Card Trigger",
            description="Delete a card reminder trigger.",
            parameters=_object_schema(
                {
                    "trigger_id": {
                        "type": "string",
                        "description": "ID of the trigger to delete.",
                    },
                },
                required=["trigger_id"],
            ),
        ),
        ToolSchema(
            name="set_companion_mood",
            label="Set Companion Mood",
            description="Update the companion's displayed mood and optional perch location.",
            parameters=_object_schema(
                {
                    "mood": {
                        "type": "string",
                        "enum": [
                            "idle",
                            "happy",
                            "alert",
                            "thinking",
                            "watching_city",
                            "sleeping",
                        ],
                        "description": "Companion mood state to display.",
                    },
                    "perch": {
                        "type": "string",
                        "enum": ["skyline_ledge", "cozy_corner", "card_edge"],
                        "description": "Optional perch target for the companion.",
                    },
                },
                required=["mood"],
            ),
        ),
    ]

    if web_search_enabled:
        schemas.append(
            ToolSchema(
                name="web_search",
                label="Web Search",
                description="Search the web for up-to-date facts and external information.",
                parameters=_object_schema(
                    {
                        "query": {
                            "type": "string",
                            "description": "Search query to look up.",
                        },
                    },
                    required=["query"],
                ),
            )
        )

    return schemas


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
            return await self._dispatch(tool_name=tool_name, arguments=arguments)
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
