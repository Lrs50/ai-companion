from ai_companion.domain.agent import ToolSchema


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
            name="list_automations",
            label="List Automations",
            description="List the user's event-driven automation rules.",
            parameters=_object_schema({}),
        ),
        ToolSchema(
            name="create_automation",
            label="Create Automation",
            description=(
                "Create an event-driven automation rule that runs automatically when an "
                "extension emits an event (e.g. event_source='google_tasks', "
                "event_type='task_completed')."
            ),
            parameters=_object_schema(
                {
                    "name": {
                        "type": "string",
                        "description": "Short human-readable name for the rule.",
                    },
                    "event_source": {
                        "type": "string",
                        "description": "Extension ID (e.g. 'google_tasks') or '*' for any.",
                    },
                    "event_type": {
                        "type": "string",
                        "description": "Event name (e.g. 'task_completed') or '*' for any.",
                    },
                    "instruction": {
                        "type": "string",
                        "description": "Exact instruction for what to do when the event fires.",
                    },
                },
                required=["name", "event_source", "event_type", "instruction"],
            ),
        ),
        ToolSchema(
            name="delete_automation",
            label="Delete Automation",
            description="Delete an event-driven automation rule by ID.",
            parameters=_object_schema(
                {
                    "automation_id": {
                        "type": "string",
                        "description": "ID of the automation rule to delete.",
                    },
                },
                required=["automation_id"],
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
