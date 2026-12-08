import uuid
from datetime import datetime

from ai_companion.domain.dashboard import DashboardRepository
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.triggers import CardTrigger, TriggerRepository, validate_trigger_schedule
from ai_companion.services.actions.parsing import (
    optional_bool,
    optional_str,
    parse_trigger_importance,
    parse_trigger_kind,
    parse_trigger_schedule,
    require_str,
)


async def apply_add_trigger(
    *,
    dashboard_repo: DashboardRepository,
    trigger_repo: TriggerRepository,
    user_id: str,
    params: dict[str, object],
    now: datetime,
) -> tuple[str, dict[str, object], dict[str, object]]:
    card_id = require_str(params, "card_id")
    target_card = await dashboard_repo.get_card(user_id=user_id, card_id=card_id)
    if target_card is None:
        raise NotFoundError("Card not found.")
    label = require_str(params, "label", max_length=120)
    trigger_kind = parse_trigger_kind(params.get("trigger_kind"))
    schedule = parse_trigger_schedule(params)
    validate_trigger_schedule(trigger_kind, schedule)
    importance = parse_trigger_importance(params.get("importance"))
    enabled_val = optional_bool(params, "enabled")
    enabled = True if enabled_val is None else enabled_val
    item_ref = optional_str(params, "item_ref", max_length=120) or None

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
    created_trigger = await trigger_repo.create_trigger(trigger)
    return (
        f'Added reminder "{created_trigger.label}"',
        {"card_id": target_card.id, "trigger_id": created_trigger.id},
        {"trigger_id": created_trigger.id},
    )


async def apply_update_trigger(
    *,
    trigger_repo: TriggerRepository,
    user_id: str,
    params: dict[str, object],
) -> tuple[str, dict[str, object], dict[str, object]]:
    trigger_id = require_str(params, "trigger_id")
    existing_trigger = await trigger_repo.get_trigger(
        user_id=user_id,
        trigger_id=trigger_id,
    )
    if existing_trigger is None:
        raise NotFoundError("Trigger not found.")

    next_label = existing_trigger.label
    if "label" in params and params.get("label") is not None:
        next_label = require_str(params, "label", max_length=120)
    next_item_ref = existing_trigger.item_ref
    if "item_ref" in params:
        next_item_ref = optional_str(params, "item_ref", max_length=120) or None
    next_kind = (
        parse_trigger_kind(params.get("trigger_kind"))
        if params.get("trigger_kind") is not None
        else existing_trigger.trigger_kind
    )
    next_schedule = parse_trigger_schedule(params, base=existing_trigger.schedule)
    validate_trigger_schedule(next_kind, next_schedule)
    next_importance = (
        parse_trigger_importance(params.get("importance"))
        if params.get("importance") is not None
        else existing_trigger.importance
    )
    enabled_opt = optional_bool(params, "enabled")
    next_enabled = existing_trigger.enabled if enabled_opt is None else enabled_opt

    undo_snapshot: dict[str, object] = {"trigger": existing_trigger.model_dump(mode="json")}
    updated_trigger = await trigger_repo.update_trigger(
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


async def apply_delete_trigger(
    *,
    trigger_repo: TriggerRepository,
    user_id: str,
    params: dict[str, object],
) -> tuple[str, dict[str, object], dict[str, object]]:
    trigger_id = require_str(params, "trigger_id")
    existing_trigger = await trigger_repo.get_trigger(
        user_id=user_id,
        trigger_id=trigger_id,
    )
    if existing_trigger is None:
        raise NotFoundError("Trigger not found.")
    undo_snapshot: dict[str, object] = {"trigger": existing_trigger.model_dump(mode="json")}
    await trigger_repo.delete_trigger(user_id=user_id, trigger_id=existing_trigger.id)
    return (
        f'Removed reminder "{existing_trigger.label}"',
        {"trigger_id": existing_trigger.id},
        undo_snapshot,
    )


async def revert_add_trigger(
    *,
    trigger_repo: TriggerRepository,
    user_id: str,
    snapshot: dict[str, object],
) -> None:
    trigger_id = require_str(snapshot, "trigger_id")
    await trigger_repo.delete_trigger(user_id=user_id, trigger_id=trigger_id)


async def revert_update_trigger(
    *,
    trigger_repo: TriggerRepository,
    snapshot: dict[str, object],
) -> None:
    prev_trigger = CardTrigger.model_validate(snapshot.get("trigger"))
    await trigger_repo.update_trigger(prev_trigger)


async def revert_delete_trigger(
    *,
    dashboard_repo: DashboardRepository,
    trigger_repo: TriggerRepository,
    user_id: str,
    snapshot: dict[str, object],
) -> None:
    prev_trigger = CardTrigger.model_validate(snapshot.get("trigger"))
    target_card = await dashboard_repo.get_card(
        user_id=user_id,
        card_id=prev_trigger.card_id,
    )
    if target_card is None:
        raise ValidationError("Cannot restore reminder because its card no longer exists.")
    await trigger_repo.create_trigger(prev_trigger)
