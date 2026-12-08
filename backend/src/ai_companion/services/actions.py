import uuid
from datetime import datetime

from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError

from ai_companion.domain.actions import (
    ActionRepository,
    ActionType,
    CompanionAction,
    is_destructive_action,
)
from ai_companion.domain.dashboard import (
    CORE_WIDGET_IDS,
    GRID_COLUMNS,
    CardConfig,
    ChecklistItem,
    CoreWidgetId,
    DashboardCard,
    DashboardRepository,
    DashboardSpace,
    default_card_config,
)
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.memory import MemoryRepository, UserMemory, normalize_category
from ai_companion.domain.triggers import (
    CardTrigger,
    TriggerImportance,
    TriggerKind,
    TriggerRepository,
    TriggerSchedule,
    validate_trigger_schedule,
)

_CORE_WIDGET_ADAPTER: TypeAdapter[CoreWidgetId] = TypeAdapter(CoreWidgetId)
_TRIGGER_KIND_ADAPTER: TypeAdapter[TriggerKind] = TypeAdapter(TriggerKind)
_TRIGGER_IMPORTANCE_ADAPTER: TypeAdapter[TriggerImportance] = TypeAdapter(TriggerImportance)


def _require_str(params: dict[str, object], key: str, *, max_length: int | None = None) -> str:
    raw = params.get(key)
    if not isinstance(raw, str):
        raise ValidationError(f"Parameter '{key}' must be a string.")
    cleaned = raw.strip()
    if not cleaned:
        raise ValidationError(f"Parameter '{key}' cannot be empty.")
    if max_length is not None and len(cleaned) > max_length:
        raise ValidationError(f"Parameter '{key}' cannot exceed {max_length} characters.")
    return cleaned


def _optional_str(
    params: dict[str, object],
    key: str,
    *,
    max_length: int | None = None,
) -> str | None:
    raw = params.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError(f"Parameter '{key}' must be a string.")
    cleaned = raw.strip()
    if max_length is not None and len(cleaned) > max_length:
        raise ValidationError(f"Parameter '{key}' cannot exceed {max_length} characters.")
    return cleaned


def _optional_int(params: dict[str, object], key: str) -> int | None:
    raw = params.get(key)
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValidationError(f"Parameter '{key}' must be an integer.")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float) and raw.is_integer():
        return int(raw)
    raise ValidationError(f"Parameter '{key}' must be an integer.")


def _optional_bool(params: dict[str, object], key: str) -> bool | None:
    raw = params.get(key)
    if raw is None:
        return None
    if not isinstance(raw, bool):
        raise ValidationError(f"Parameter '{key}' must be a boolean.")
    return raw


def _validate_card_bounds(*, x: int, y: int, w: int, h: int) -> None:
    if not (0 <= x < GRID_COLUMNS):
        raise ValidationError(f"Card x must be between 0 and {GRID_COLUMNS - 1}.")
    if not (0 <= y <= 200):
        raise ValidationError("Card y must be between 0 and 200.")
    if not (2 <= w <= GRID_COLUMNS):
        raise ValidationError(f"Card w must be between 2 and {GRID_COLUMNS}.")
    if not (1 <= h <= 20):
        raise ValidationError("Card h must be between 1 and 20.")
    if x + w > GRID_COLUMNS:
        raise ValidationError(f"Card x + w ({x + w}) exceeds {GRID_COLUMNS} grid columns.")


def _parse_checklist_items(raw: object) -> list[ChecklistItem]:
    if not isinstance(raw, list):
        raise ValidationError("Checklist items must be a list.")
    items: list[ChecklistItem] = []
    for entry in raw:
        if isinstance(entry, str):
            text = entry.strip()
            if text:
                items.append(ChecklistItem(id=str(uuid.uuid4()), text=text, done=False))
        elif isinstance(entry, dict):
            text_val = entry.get("text")
            if not isinstance(text_val, str) or not text_val.strip():
                raise ValidationError("Each checklist item must include non-empty text.")
            id_val = entry.get("id")
            item_id = (
                id_val.strip() if isinstance(id_val, str) and id_val.strip() else str(uuid.uuid4())
            )
            done_val = entry.get("done", False)
            if not isinstance(done_val, bool):
                raise ValidationError("Checklist item 'done' must be a boolean.")
            items.append(ChecklistItem(id=item_id, text=text_val.strip(), done=done_val))
        else:
            raise ValidationError("Each checklist item must be a string or object.")
    return items


def _parse_widget_id(raw: object) -> CoreWidgetId:
    if raw is None:
        return "core.note"
    if not isinstance(raw, str) or raw not in CORE_WIDGET_IDS:
        raise ValidationError(
            "widget_id must be one of 'core.note', 'core.checklist', 'core.memory'."
        )
    return _CORE_WIDGET_ADAPTER.validate_python(raw)


def _parse_trigger_kind(raw: object) -> TriggerKind:
    try:
        return _TRIGGER_KIND_ADAPTER.validate_python(raw)
    except PydanticValidationError as exc:
        raise ValidationError(
            "trigger_kind must be one of 'time_of_day', 'interval', or 'unchecked_by'."
        ) from exc


def _parse_trigger_importance(raw: object) -> TriggerImportance:
    if raw is None:
        return "low"
    try:
        return _TRIGGER_IMPORTANCE_ADAPTER.validate_python(raw)
    except PydanticValidationError as exc:
        raise ValidationError("importance must be one of 'low', 'normal', or 'high'.") from exc


def _parse_trigger_schedule(
    params: dict[str, object],
    *,
    base: TriggerSchedule | None = None,
) -> TriggerSchedule:
    raw_schedule = params.get("schedule")
    if isinstance(raw_schedule, dict):
        try:
            return TriggerSchedule.model_validate(raw_schedule)
        except PydanticValidationError as exc:
            raise ValidationError(f"Invalid trigger schedule: {exc}") from exc

    time_hhmm = base.time_hhmm if base is not None else None
    interval_minutes = base.interval_minutes if base is not None else None
    days_of_week = base.days_of_week if base is not None else None

    if "time_hhmm" in params:
        time_hhmm = _optional_str(params, "time_hhmm")
    if "interval_minutes" in params:
        interval_minutes = _optional_int(params, "interval_minutes")
    if "days_of_week" in params:
        raw_days = params.get("days_of_week")
        if raw_days is None:
            days_of_week = None
        elif isinstance(raw_days, list) and all(
            isinstance(d, int) and not isinstance(d, bool) for d in raw_days
        ):
            days_of_week = list(raw_days)
        else:
            raise ValidationError("days_of_week must be a list of integers (0-6).")

    try:
        return TriggerSchedule(
            time_hhmm=time_hhmm,
            interval_minutes=interval_minutes,
            days_of_week=days_of_week,
        )
    except PydanticValidationError as exc:
        raise ValidationError(f"Invalid trigger schedule: {exc}") from exc


def _normalize_memory_category(raw: str) -> str:
    try:
        return normalize_category(raw)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


class CompanionActionService:
    def __init__(
        self,
        *,
        action_repo: ActionRepository,
        dashboard_repo: DashboardRepository,
        memory_repo: MemoryRepository,
        trigger_repo: TriggerRepository,
    ) -> None:
        self._action_repo = action_repo
        self._dashboard_repo = dashboard_repo
        self._memory_repo = memory_repo
        self._trigger_repo = trigger_repo

    async def get_action(self, *, user_id: str, action_id: str) -> CompanionAction | None:
        return await self._action_repo.get_action(user_id=user_id, action_id=action_id)

    async def list_actions_for_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        limit: int = 50,
    ) -> list[CompanionAction]:
        return await self._action_repo.list_actions_for_thread(
            user_id=user_id,
            thread_id=thread_id,
            limit=limit,
        )

    async def execute_or_stage(
        self,
        *,
        user_id: str,
        thread_id: str,
        action_type: ActionType,
        params: dict[str, object],
        now: datetime,
    ) -> CompanionAction:
        if is_destructive_action(action_type):
            return await self._stage_destructive(
                user_id=user_id,
                thread_id=thread_id,
                action_type=action_type,
                params=params,
                now=now,
            )

        summary, normalized_params, undo_snapshot = await self._apply_non_destructive(
            user_id=user_id,
            action_type=action_type,
            params=params,
            now=now,
        )
        action = CompanionAction(
            id=str(uuid.uuid4()),
            user_id=user_id,
            thread_id=thread_id,
            message_id=None,
            action_type=action_type,
            summary=summary,
            is_destructive=False,
            status="applied",
            params=normalized_params,
            undo_snapshot=undo_snapshot,
            created_at=now,
            resolved_at=now,
        )
        return await self._action_repo.create_action(action)

    async def confirm_action(
        self,
        *,
        user_id: str,
        action_id: str,
        now: datetime,
    ) -> CompanionAction:
        action = await self._action_repo.get_action(user_id=user_id, action_id=action_id)
        if action is None:
            raise NotFoundError("Action not found.")
        if action.status != "pending":
            raise ValidationError(f"Action cannot be confirmed from status '{action.status}'.")

        summary, undo_snapshot = await self._apply_destructive(
            user_id=user_id,
            action_type=action.action_type,
            params=action.params,
        )
        updated = action.model_copy(
            update={
                "summary": summary,
                "status": "applied",
                "undo_snapshot": undo_snapshot,
                "resolved_at": now,
            }
        )
        return await self._action_repo.update_action(updated)

    async def cancel_action(
        self,
        *,
        user_id: str,
        action_id: str,
        now: datetime,
    ) -> CompanionAction:
        action = await self._action_repo.get_action(user_id=user_id, action_id=action_id)
        if action is None:
            raise NotFoundError("Action not found.")
        if action.status != "pending":
            raise ValidationError(f"Action cannot be cancelled from status '{action.status}'.")

        updated = action.model_copy(
            update={
                "status": "cancelled",
                "resolved_at": now,
            }
        )
        return await self._action_repo.update_action(updated)

    async def undo_action(
        self,
        *,
        user_id: str,
        action_id: str,
        now: datetime,
    ) -> CompanionAction:
        action = await self._action_repo.get_action(user_id=user_id, action_id=action_id)
        if action is None:
            raise NotFoundError("Action not found.")
        if action.status != "applied":
            raise ValidationError(f"Action cannot be undone from status '{action.status}'.")

        await self._revert_snapshot(
            user_id=user_id,
            action_type=action.action_type,
            snapshot=action.undo_snapshot,
            now=now,
        )
        updated = action.model_copy(
            update={
                "status": "reverted",
                "resolved_at": now,
            }
        )
        return await self._action_repo.update_action(updated)

    async def attach_actions_to_message(
        self,
        *,
        user_id: str,
        action_ids: list[str],
        message_id: str,
    ) -> list[CompanionAction]:
        attached: list[CompanionAction] = []
        for action_id in action_ids:
            action = await self._action_repo.get_action(user_id=user_id, action_id=action_id)
            if action is None:
                continue
            updated = await self._action_repo.update_action(
                action.model_copy(update={"message_id": message_id})
            )
            attached.append(updated)
        return attached

    async def _stage_destructive(
        self,
        *,
        user_id: str,
        thread_id: str,
        action_type: ActionType,
        params: dict[str, object],
        now: datetime,
    ) -> CompanionAction:
        if action_type == "delete_space":
            space_id = _require_str(params, "space_id")
            spaces = await self._dashboard_repo.list_spaces(user_id)
            target = next((space for space in spaces if space.id == space_id), None)
            if target is None:
                raise NotFoundError("Workspace not found.")
            if len(spaces) <= 1:
                raise ValidationError("You must keep at least one workspace.")
            cards = await self._dashboard_repo.list_cards(user_id=user_id, space_id=target.id)
            if len(cards) == 0:
                summary = f'Delete workspace "{target.name}"?'
            elif len(cards) == 1:
                summary = f'Delete workspace "{target.name}" and its 1 card?'
            else:
                summary = f'Delete workspace "{target.name}" and its {len(cards)} cards?'
            staged_params: dict[str, object] = {"space_id": target.id}
        elif action_type == "delete_card":
            card_id = _require_str(params, "card_id")
            card = await self._dashboard_repo.get_card(user_id=user_id, card_id=card_id)
            if card is None:
                raise NotFoundError("Card not found.")
            title = card.config.title or card.widget_id
            summary = f'Delete card "{title}"?'
            staged_params = {"card_id": card.id}
        elif action_type == "clear_memory":
            category = _normalize_memory_category(_require_str(params, "category"))
            existing = await self._memory_repo.get_memory(user_id=user_id, category=category)
            if existing is None:
                raise NotFoundError(f"Memory category '{category}' not found.")
            summary = f'Clear memory category "{category}"?'
            staged_params = {"category": category}
        else:
            raise ValidationError(f"Unsupported destructive action '{action_type}'.")

        action = CompanionAction(
            id=str(uuid.uuid4()),
            user_id=user_id,
            thread_id=thread_id,
            message_id=None,
            action_type=action_type,
            summary=summary,
            is_destructive=True,
            status="pending",
            params=staged_params,
            undo_snapshot={},
            created_at=now,
            resolved_at=None,
        )
        return await self._action_repo.create_action(action)

    async def _apply_destructive(
        self,
        *,
        user_id: str,
        action_type: ActionType,
        params: dict[str, object],
    ) -> tuple[str, dict[str, object]]:
        if action_type == "delete_space":
            space_id = _require_str(params, "space_id")
            spaces = await self._dashboard_repo.list_spaces(user_id)
            target = next((space for space in spaces if space.id == space_id), None)
            if target is None:
                raise NotFoundError("Workspace not found.")
            if len(spaces) <= 1:
                raise ValidationError("You must keep at least one workspace.")
            cards = await self._dashboard_repo.list_cards(user_id=user_id, space_id=target.id)
            triggers: list[CardTrigger] = []
            for card in cards:
                card_triggers = await self._trigger_repo.list_triggers_for_card(
                    user_id=user_id,
                    card_id=card.id,
                )
                triggers.extend(card_triggers)
            undo_snapshot: dict[str, object] = {
                "space": target.model_dump(mode="json"),
                "cards": [card.model_dump(mode="json") for card in cards],
                "triggers": [trigger.model_dump(mode="json") for trigger in triggers],
            }
            await self._dashboard_repo.delete_space(user_id=user_id, space_id=target.id)
            return f'Deleted workspace "{target.name}"', undo_snapshot

        if action_type == "delete_card":
            card_id = _require_str(params, "card_id")
            target_card = await self._dashboard_repo.get_card(user_id=user_id, card_id=card_id)
            if target_card is None:
                raise NotFoundError("Card not found.")
            card_triggers = await self._trigger_repo.list_triggers_for_card(
                user_id=user_id,
                card_id=target_card.id,
            )
            undo_snapshot = {
                "card": target_card.model_dump(mode="json"),
                "triggers": [trigger.model_dump(mode="json") for trigger in card_triggers],
            }
            await self._dashboard_repo.delete_card(user_id=user_id, card_id=target_card.id)
            title = target_card.config.title or target_card.widget_id
            return f'Deleted card "{title}"', undo_snapshot

        if action_type == "clear_memory":
            category = _normalize_memory_category(_require_str(params, "category"))
            existing = await self._memory_repo.get_memory(user_id=user_id, category=category)
            if existing is None:
                raise NotFoundError(f"Memory category '{category}' not found.")
            undo_snapshot = {"memory": existing.model_dump(mode="json")}
            await self._memory_repo.delete_memory(user_id=user_id, category=category)
            return f'Cleared memory "{category}"', undo_snapshot

        raise ValidationError(f"Unsupported destructive action '{action_type}'.")

    async def _apply_non_destructive(
        self,
        *,
        user_id: str,
        action_type: ActionType,
        params: dict[str, object],
        now: datetime,
    ) -> tuple[str, dict[str, object], dict[str, object]]:
        if action_type == "create_space":
            name = _require_str(params, "name", max_length=40)
            spaces = await self._dashboard_repo.list_spaces(user_id)
            next_pos = max((space.position for space in spaces), default=-1) + 1
            created = await self._dashboard_repo.create_space(
                space_id=str(uuid.uuid4()),
                user_id=user_id,
                name=name,
                position=next_pos,
                created_at=now,
            )
            return (
                f'Created workspace "{created.name}"',
                {"name": created.name},
                {"space_id": created.id},
            )

        if action_type == "rename_space":
            space_id = _require_str(params, "space_id")
            name = _require_str(params, "name", max_length=40)
            existing_space = await self._dashboard_repo.get_space(user_id, space_id)
            if existing_space is None:
                raise NotFoundError("Workspace not found.")
            updated_space = await self._dashboard_repo.rename_space(
                user_id=user_id,
                space_id=space_id,
                name=name,
            )
            if updated_space is None:
                raise NotFoundError("Workspace not found.")
            return (
                f'Renamed workspace "{existing_space.name}" to "{updated_space.name}"',
                {"space_id": space_id, "name": updated_space.name},
                {"space_id": existing_space.id, "previous_name": existing_space.name},
            )

        if action_type == "create_card":
            space_id_opt = _optional_str(params, "space_id")
            if space_id_opt:
                space = await self._dashboard_repo.get_space(user_id, space_id_opt)
                if space is None:
                    raise NotFoundError("Workspace not found.")
            else:
                spaces = await self._dashboard_repo.list_spaces(user_id)
                if not spaces:
                    raise NotFoundError("Workspace not found.")
                space = spaces[0]

            widget_id = _parse_widget_id(params.get("widget_id"))
            existing_cards = await self._dashboard_repo.list_cards(
                user_id=user_id,
                space_id=space.id,
            )
            default_y = max((card.y + card.h for card in existing_cards), default=0)
            x = _optional_int(params, "x")
            y = _optional_int(params, "y")
            w = _optional_int(params, "w")
            h = _optional_int(params, "h")
            final_x = x if x is not None else 0
            final_y = y if y is not None else min(default_y, 200)
            final_w = w if w is not None else 4
            final_h = h if h is not None else 3
            _validate_card_bounds(x=final_x, y=final_y, w=final_w, h=final_h)

            raw_config = params.get("config")
            config_source: dict[str, object] = (
                dict(raw_config) if isinstance(raw_config, dict) else {}
            )
            title = _optional_str(params, "title", max_length=80) or _optional_str(
                config_source, "title", max_length=80
            )
            content = params.get("content") if "content" in params else config_source.get("content")
            if content is not None and not isinstance(content, str):
                raise ValidationError("Card content must be a string.")
            raw_items = params.get("items") if "items" in params else config_source.get("items")
            items = _parse_checklist_items(raw_items) if raw_items is not None else None
            raw_category = _optional_str(params, "category", max_length=64) or _optional_str(
                config_source, "category", max_length=64
            )
            category = _normalize_memory_category(raw_category) if raw_category else None

            config = default_card_config(
                widget_id,
                CardConfig(
                    title=title or None,
                    content=content,
                    items=items,
                    category=category,
                ),
            )
            card = DashboardCard(
                id=str(uuid.uuid4()),
                user_id=user_id,
                space_id=space.id,
                extension_id=None,
                widget_id=widget_id,
                x=final_x,
                y=final_y,
                w=final_w,
                h=final_h,
                config=config,
                created_at=now,
                updated_at=now,
            )
            created_card = await self._dashboard_repo.create_card(card)
            label = created_card.config.title or created_card.widget_id
            return (
                f'Added card "{label}"',
                {
                    "space_id": space.id,
                    "widget_id": widget_id,
                    "title": created_card.config.title,
                },
                {"card_id": created_card.id},
            )

        if action_type == "update_card":
            card_id = _require_str(params, "card_id")
            existing_card = await self._dashboard_repo.get_card(user_id=user_id, card_id=card_id)
            if existing_card is None:
                raise NotFoundError("Card not found.")

            next_x = _optional_int(params, "x")
            next_y = _optional_int(params, "y")
            next_w = _optional_int(params, "w")
            next_h = _optional_int(params, "h")
            final_x = next_x if next_x is not None else existing_card.x
            final_y = next_y if next_y is not None else existing_card.y
            final_w = next_w if next_w is not None else existing_card.w
            final_h = next_h if next_h is not None else existing_card.h
            _validate_card_bounds(x=final_x, y=final_y, w=final_w, h=final_h)

            raw_config = params.get("config")
            config_patch: dict[str, object] = (
                dict(raw_config) if isinstance(raw_config, dict) else {}
            )
            next_title = existing_card.config.title
            if "title" in params:
                next_title = _optional_str(params, "title", max_length=80) or None
            elif "title" in config_patch:
                next_title = _optional_str(config_patch, "title", max_length=80) or None

            next_content = existing_card.config.content
            if "content" in params:
                raw_content = params.get("content")
                if raw_content is not None and not isinstance(raw_content, str):
                    raise ValidationError("Card content must be a string.")
                next_content = raw_content
            elif "content" in config_patch:
                raw_content = config_patch.get("content")
                if raw_content is not None and not isinstance(raw_content, str):
                    raise ValidationError("Card content must be a string.")
                next_content = raw_content

            next_items = existing_card.config.items
            if "items" in params and params.get("items") is not None:
                next_items = _parse_checklist_items(params.get("items"))
            elif "items" in config_patch and config_patch.get("items") is not None:
                next_items = _parse_checklist_items(config_patch.get("items"))

            next_category = existing_card.config.category
            if "category" in params:
                cat_val = _optional_str(params, "category", max_length=64)
                next_category = _normalize_memory_category(cat_val) if cat_val else None
            elif "category" in config_patch:
                cat_val = _optional_str(config_patch, "category", max_length=64)
                next_category = _normalize_memory_category(cat_val) if cat_val else None

            next_config = CardConfig(
                title=next_title,
                content=next_content,
                items=next_items,
                category=next_category,
            )
            undo_snapshot: dict[str, object] = {"card": existing_card.model_dump(mode="json")}
            updated_card = await self._dashboard_repo.update_card(
                user_id=user_id,
                card_id=existing_card.id,
                x=final_x,
                y=final_y,
                w=final_w,
                h=final_h,
                config=next_config,
                updated_at=now,
            )
            if updated_card is None:
                raise NotFoundError("Card not found.")
            label = updated_card.config.title or updated_card.widget_id
            return (
                f'Updated card "{label}"',
                {"card_id": existing_card.id},
                undo_snapshot,
            )

        if action_type == "move_card":
            card_id = _require_str(params, "card_id")
            existing_card = await self._dashboard_repo.get_card(user_id=user_id, card_id=card_id)
            if existing_card is None:
                raise NotFoundError("Card not found.")

            target_space_id = (
                _optional_str(params, "target_space_id")
                or _optional_str(params, "space_id")
                or existing_card.space_id
            )
            next_x = _optional_int(params, "x")
            next_y = _optional_int(params, "y")
            next_w = _optional_int(params, "w")
            next_h = _optional_int(params, "h")
            final_x = next_x if next_x is not None else existing_card.x
            final_y = next_y if next_y is not None else existing_card.y
            final_w = next_w if next_w is not None else existing_card.w
            final_h = next_h if next_h is not None else existing_card.h
            _validate_card_bounds(x=final_x, y=final_y, w=final_w, h=final_h)

            card_triggers = await self._trigger_repo.list_triggers_for_card(
                user_id=user_id,
                card_id=existing_card.id,
            )
            undo_snapshot = {
                "card": existing_card.model_dump(mode="json"),
                "triggers": [trigger.model_dump(mode="json") for trigger in card_triggers],
            }
            label = existing_card.config.title or existing_card.widget_id

            if target_space_id != existing_card.space_id:
                target_space = await self._dashboard_repo.get_space(user_id, target_space_id)
                if target_space is None:
                    raise NotFoundError("Target workspace not found.")
                await self._dashboard_repo.delete_card(user_id=user_id, card_id=existing_card.id)
                moved_card = existing_card.model_copy(
                    update={
                        "space_id": target_space.id,
                        "x": final_x,
                        "y": final_y,
                        "w": final_w,
                        "h": final_h,
                        "updated_at": now,
                    }
                )
                await self._dashboard_repo.create_card(moved_card)
                for trigger in card_triggers:
                    await self._trigger_repo.create_trigger(trigger)
                summary = f'Moved card "{label}" to "{target_space.name}"'
            else:
                await self._dashboard_repo.update_card(
                    user_id=user_id,
                    card_id=existing_card.id,
                    x=final_x,
                    y=final_y,
                    w=final_w,
                    h=final_h,
                    config=existing_card.config,
                    updated_at=now,
                )
                summary = f'Moved card "{label}"'

            return (
                summary,
                {
                    "card_id": existing_card.id,
                    "space_id": target_space_id,
                    "x": final_x,
                    "y": final_y,
                    "w": final_w,
                    "h": final_h,
                },
                undo_snapshot,
            )

        if action_type == "add_checklist_item":
            card_id = _require_str(params, "card_id")
            text = _require_str(params, "text", max_length=240)
            done = _optional_bool(params, "done") or False
            existing_card = await self._dashboard_repo.get_card(user_id=user_id, card_id=card_id)
            if existing_card is None:
                raise NotFoundError("Card not found.")
            if existing_card.widget_id != "core.checklist":
                raise ValidationError("Target card is not a checklist.")

            undo_snapshot = {"card": existing_card.model_dump(mode="json")}
            new_item = ChecklistItem(id=str(uuid.uuid4()), text=text, done=done)
            updated_items = [*(existing_card.config.items or []), new_item]
            updated_config = existing_card.config.model_copy(update={"items": updated_items})
            await self._dashboard_repo.update_card(
                user_id=user_id,
                card_id=existing_card.id,
                x=existing_card.x,
                y=existing_card.y,
                w=existing_card.w,
                h=existing_card.h,
                config=updated_config,
                updated_at=now,
            )
            card_label = existing_card.config.title or "Checklist"
            return (
                f'Added "{text}" to "{card_label}"',
                {"card_id": existing_card.id, "item_id": new_item.id, "text": text},
                undo_snapshot,
            )

        if action_type == "toggle_checklist_item":
            card_id = _require_str(params, "card_id")
            item_id = _optional_str(params, "item_id")
            item_text = _optional_str(params, "item_text") or _optional_str(params, "text")
            explicit_done = _optional_bool(params, "done")
            if not item_id and not item_text:
                raise ValidationError("Provide 'item_id' or 'text' to identify the checklist item.")

            existing_card = await self._dashboard_repo.get_card(user_id=user_id, card_id=card_id)
            if existing_card is None:
                raise NotFoundError("Card not found.")
            if existing_card.widget_id != "core.checklist":
                raise ValidationError("Target card is not a checklist.")

            items = list(existing_card.config.items or [])
            target_index: int | None = None
            if item_id:
                for idx, item in enumerate(items):
                    if item.id == item_id:
                        target_index = idx
                        break
            if target_index is None and item_text:
                needle = item_text.lower()
                for idx, item in enumerate(items):
                    if item.text.strip().lower() == needle:
                        target_index = idx
                        break
                if target_index is None:
                    for idx, item in enumerate(items):
                        if needle in item.text.strip().lower():
                            target_index = idx
                            break
            if target_index is None:
                raise NotFoundError("Checklist item not found.")

            undo_snapshot = {"card": existing_card.model_dump(mode="json")}
            target_item = items[target_index]
            next_done = explicit_done if explicit_done is not None else (not target_item.done)
            items[target_index] = target_item.model_copy(update={"done": next_done})
            updated_config = existing_card.config.model_copy(update={"items": items})
            await self._dashboard_repo.update_card(
                user_id=user_id,
                card_id=existing_card.id,
                x=existing_card.x,
                y=existing_card.y,
                w=existing_card.w,
                h=existing_card.h,
                config=updated_config,
                updated_at=now,
            )
            verb = "Checked" if next_done else "Unchecked"
            return (
                f'{verb} "{target_item.text}"',
                {"card_id": existing_card.id, "item_id": target_item.id, "done": next_done},
                undo_snapshot,
            )

        if action_type == "upsert_memory":
            category = _normalize_memory_category(_require_str(params, "category"))
            raw_content = (
                params.get("content_md") if "content_md" in params else params.get("content")
            )
            if not isinstance(raw_content, str):
                raise ValidationError("Parameter 'content_md' must be a string.")
            if len(raw_content) > 16000:
                raise ValidationError("Memory content cannot exceed 16000 characters.")
            existing_mem = await self._memory_repo.get_memory(user_id=user_id, category=category)
            undo_snapshot = {
                "category": category,
                "previous": existing_mem.model_dump(mode="json") if existing_mem else None,
            }
            await self._memory_repo.upsert_memory(
                user_id=user_id,
                category=category,
                content_md=raw_content,
                updated_at=now,
            )
            verb = "Updated" if existing_mem is not None else "Saved"
            return (
                f'{verb} memory "{category}"',
                {"category": category},
                undo_snapshot,
            )

        if action_type == "add_trigger":
            card_id = _require_str(params, "card_id")
            target_card = await self._dashboard_repo.get_card(user_id=user_id, card_id=card_id)
            if target_card is None:
                raise NotFoundError("Card not found.")
            label = _require_str(params, "label", max_length=120)
            trigger_kind = _parse_trigger_kind(params.get("trigger_kind"))
            schedule = _parse_trigger_schedule(params)
            validate_trigger_schedule(trigger_kind, schedule)
            importance = _parse_trigger_importance(params.get("importance"))
            enabled_val = _optional_bool(params, "enabled")
            enabled = True if enabled_val is None else enabled_val
            item_ref = _optional_str(params, "item_ref", max_length=120) or None

            trigger = CardTrigger(
                id=str(uuid.uuid4()),
                user_id=user_id,
                card_id=target_card.id,
                label=label,
                item_ref=item_ref,
                trigger_kind=trigger_kind,
                schedule=schedule,
                importance=importance,
                enabled=enabled,
                last_fired_at=None,
                created_at=now,
            )
            created_trigger = await self._trigger_repo.create_trigger(trigger)
            return (
                f'Added reminder "{created_trigger.label}"',
                {"card_id": target_card.id, "trigger_id": created_trigger.id},
                {"trigger_id": created_trigger.id},
            )

        if action_type == "update_trigger":
            trigger_id = _require_str(params, "trigger_id")
            existing_trigger = await self._trigger_repo.get_trigger(
                user_id=user_id,
                trigger_id=trigger_id,
            )
            if existing_trigger is None:
                raise NotFoundError("Trigger not found.")

            next_label = existing_trigger.label
            if "label" in params and params.get("label") is not None:
                next_label = _require_str(params, "label", max_length=120)
            next_item_ref = existing_trigger.item_ref
            if "item_ref" in params:
                next_item_ref = _optional_str(params, "item_ref", max_length=120) or None
            next_kind = (
                _parse_trigger_kind(params.get("trigger_kind"))
                if params.get("trigger_kind") is not None
                else existing_trigger.trigger_kind
            )
            next_schedule = _parse_trigger_schedule(params, base=existing_trigger.schedule)
            validate_trigger_schedule(next_kind, next_schedule)
            next_importance = (
                _parse_trigger_importance(params.get("importance"))
                if params.get("importance") is not None
                else existing_trigger.importance
            )
            enabled_opt = _optional_bool(params, "enabled")
            next_enabled = existing_trigger.enabled if enabled_opt is None else enabled_opt

            undo_snapshot = {"trigger": existing_trigger.model_dump(mode="json")}
            updated_trigger = await self._trigger_repo.update_trigger(
                existing_trigger.model_copy(
                    update={
                        "label": next_label,
                        "item_ref": next_item_ref,
                        "trigger_kind": next_kind,
                        "schedule": next_schedule,
                        "importance": next_importance,
                        "enabled": next_enabled,
                    }
                )
            )
            return (
                f'Updated reminder "{updated_trigger.label}"',
                {"trigger_id": updated_trigger.id},
                undo_snapshot,
            )

        if action_type == "delete_trigger":
            trigger_id = _require_str(params, "trigger_id")
            existing_trigger = await self._trigger_repo.get_trigger(
                user_id=user_id,
                trigger_id=trigger_id,
            )
            if existing_trigger is None:
                raise NotFoundError("Trigger not found.")
            undo_snapshot = {"trigger": existing_trigger.model_dump(mode="json")}
            await self._trigger_repo.delete_trigger(user_id=user_id, trigger_id=existing_trigger.id)
            return (
                f'Removed reminder "{existing_trigger.label}"',
                {"trigger_id": existing_trigger.id},
                undo_snapshot,
            )

        raise ValidationError(f"Unsupported action type '{action_type}'.")

    async def _revert_snapshot(
        self,
        *,
        user_id: str,
        action_type: ActionType,
        snapshot: dict[str, object],
        now: datetime,
    ) -> None:
        if action_type == "create_space":
            space_id = _require_str(snapshot, "space_id")
            spaces = await self._dashboard_repo.list_spaces(user_id)
            if len(spaces) <= 1:
                raise ValidationError(
                    "Cannot undo workspace creation when only one workspace exists."
                )
            await self._dashboard_repo.delete_space(user_id=user_id, space_id=space_id)
            return

        if action_type == "rename_space":
            space_id = _require_str(snapshot, "space_id")
            previous_name = _require_str(snapshot, "previous_name", max_length=40)
            restored = await self._dashboard_repo.rename_space(
                user_id=user_id,
                space_id=space_id,
                name=previous_name,
            )
            if restored is None:
                raise NotFoundError("Workspace not found.")
            return

        if action_type == "delete_space":
            space = DashboardSpace.model_validate(snapshot.get("space"))
            raw_cards = snapshot.get("cards")
            raw_triggers = snapshot.get("triggers")
            cards = (
                [DashboardCard.model_validate(item) for item in raw_cards]
                if isinstance(raw_cards, list)
                else []
            )
            triggers = (
                [CardTrigger.model_validate(item) for item in raw_triggers]
                if isinstance(raw_triggers, list)
                else []
            )
            await self._dashboard_repo.create_space(
                space_id=space.id,
                user_id=user_id,
                name=space.name,
                position=space.position,
                created_at=space.created_at,
            )
            for card in cards:
                await self._dashboard_repo.create_card(card)
            for trigger in triggers:
                await self._trigger_repo.create_trigger(trigger)
            return

        if action_type == "create_card":
            card_id = _require_str(snapshot, "card_id")
            await self._dashboard_repo.delete_card(user_id=user_id, card_id=card_id)
            return

        if action_type in {"update_card", "add_checklist_item", "toggle_checklist_item"}:
            prev_card = DashboardCard.model_validate(snapshot.get("card"))
            updated = await self._dashboard_repo.update_card(
                user_id=user_id,
                card_id=prev_card.id,
                x=prev_card.x,
                y=prev_card.y,
                w=prev_card.w,
                h=prev_card.h,
                config=prev_card.config,
                updated_at=now,
            )
            if updated is None:
                raise NotFoundError("Card no longer exists to restore.")
            return

        if action_type == "move_card":
            prev_card = DashboardCard.model_validate(snapshot.get("card"))
            current_card = await self._dashboard_repo.get_card(
                user_id=user_id,
                card_id=prev_card.id,
            )
            if current_card is None:
                raise NotFoundError("Card no longer exists to restore.")
            if current_card.space_id != prev_card.space_id:
                prev_space = await self._dashboard_repo.get_space(user_id, prev_card.space_id)
                if prev_space is None:
                    raise ValidationError("Original workspace no longer exists.")
                current_triggers = await self._trigger_repo.list_triggers_for_card(
                    user_id=user_id,
                    card_id=current_card.id,
                )
                await self._dashboard_repo.delete_card(user_id=user_id, card_id=current_card.id)
                await self._dashboard_repo.create_card(
                    prev_card.model_copy(update={"updated_at": now})
                )
                for trigger in current_triggers:
                    await self._trigger_repo.create_trigger(trigger)
            else:
                await self._dashboard_repo.update_card(
                    user_id=user_id,
                    card_id=prev_card.id,
                    x=prev_card.x,
                    y=prev_card.y,
                    w=prev_card.w,
                    h=prev_card.h,
                    config=prev_card.config,
                    updated_at=now,
                )
            return

        if action_type == "delete_card":
            prev_card = DashboardCard.model_validate(snapshot.get("card"))
            target_space = await self._dashboard_repo.get_space(user_id, prev_card.space_id)
            if target_space is None:
                raise ValidationError("Cannot restore card because its workspace no longer exists.")
            await self._dashboard_repo.create_card(prev_card)
            raw_triggers = snapshot.get("triggers")
            if isinstance(raw_triggers, list):
                for item in raw_triggers:
                    trigger = CardTrigger.model_validate(item)
                    await self._trigger_repo.create_trigger(trigger)
            return

        if action_type == "upsert_memory":
            category = _normalize_memory_category(_require_str(snapshot, "category"))
            prev_raw = snapshot.get("previous")
            if prev_raw is None:
                await self._memory_repo.delete_memory(user_id=user_id, category=category)
            else:
                prev_mem = UserMemory.model_validate(prev_raw)
                await self._memory_repo.upsert_memory(
                    user_id=user_id,
                    category=prev_mem.category,
                    content_md=prev_mem.content_md,
                    updated_at=prev_mem.updated_at,
                )
            return

        if action_type == "clear_memory":
            prev_mem = UserMemory.model_validate(snapshot.get("memory"))
            await self._memory_repo.upsert_memory(
                user_id=user_id,
                category=prev_mem.category,
                content_md=prev_mem.content_md,
                updated_at=prev_mem.updated_at,
            )
            return

        if action_type == "add_trigger":
            trigger_id = _require_str(snapshot, "trigger_id")
            await self._trigger_repo.delete_trigger(user_id=user_id, trigger_id=trigger_id)
            return

        if action_type == "update_trigger":
            prev_trigger = CardTrigger.model_validate(snapshot.get("trigger"))
            await self._trigger_repo.update_trigger(prev_trigger)
            return

        if action_type == "delete_trigger":
            prev_trigger = CardTrigger.model_validate(snapshot.get("trigger"))
            target_card = await self._dashboard_repo.get_card(
                user_id=user_id,
                card_id=prev_trigger.card_id,
            )
            if target_card is None:
                raise ValidationError("Cannot restore reminder because its card no longer exists.")
            await self._trigger_repo.create_trigger(prev_trigger)
            return

        raise ValidationError(f"Cannot undo action type '{action_type}'.")
