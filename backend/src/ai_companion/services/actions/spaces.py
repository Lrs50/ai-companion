import uuid
from datetime import datetime

from ai_companion.domain.dashboard import DashboardCard, DashboardRepository, DashboardSpace
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.triggers import CardTrigger, TriggerRepository
from ai_companion.services.actions.parsing import require_str


async def stage_delete_space(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    params: dict[str, object],
) -> tuple[str, dict[str, object]]:
    space_id = require_str(params, "space_id")
    spaces = await dashboard_repo.list_spaces(user_id)
    target = next((space for space in spaces if space.id == space_id), None)
    if target is None:
        raise NotFoundError("Workspace not found.")
    if len(spaces) <= 1:
        raise ValidationError("You must keep at least one workspace.")
    cards = await dashboard_repo.list_cards(user_id=user_id, space_id=target.id)
    if len(cards) == 0:
        summary = f'Delete workspace "{target.name}"?'
    elif len(cards) == 1:
        summary = f'Delete workspace "{target.name}" and its 1 card?'
    else:
        summary = f'Delete workspace "{target.name}" and its {len(cards)} cards?'
    return summary, {"space_id": target.id}


async def apply_delete_space(
    *,
    dashboard_repo: DashboardRepository,
    trigger_repo: TriggerRepository,
    user_id: str,
    params: dict[str, object],
) -> tuple[str, dict[str, object]]:
    space_id = require_str(params, "space_id")
    spaces = await dashboard_repo.list_spaces(user_id)
    target = next((space for space in spaces if space.id == space_id), None)
    if target is None:
        raise NotFoundError("Workspace not found.")
    if len(spaces) <= 1:
        raise ValidationError("You must keep at least one workspace.")
    cards = await dashboard_repo.list_cards(user_id=user_id, space_id=target.id)
    triggers: list[CardTrigger] = []
    for card in cards:
        card_triggers = await trigger_repo.list_triggers_for_card(
            user_id=user_id,
            card_id=card.id,
        )
        triggers.extend(card_triggers)
    undo_snapshot: dict[str, object] = {
        "space": target.model_dump(mode="json"),
        "cards": [card.model_dump(mode="json") for card in cards],
        "triggers": [trigger.model_dump(mode="json") for trigger in triggers],
    }
    await dashboard_repo.delete_space(user_id=user_id, space_id=target.id)
    return f'Deleted workspace "{target.name}"', undo_snapshot


async def apply_create_space(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    params: dict[str, object],
    now: datetime,
) -> tuple[str, dict[str, object], dict[str, object]]:
    name = require_str(params, "name", max_length=40)
    spaces = await dashboard_repo.list_spaces(user_id)
    next_pos = max((space.position for space in spaces), default=-1) + 1
    created = await dashboard_repo.create_space(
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


async def apply_rename_space(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    params: dict[str, object],
) -> tuple[str, dict[str, object], dict[str, object]]:
    space_id = require_str(params, "space_id")
    name = require_str(params, "name", max_length=40)
    existing_space = await dashboard_repo.get_space(user_id, space_id)
    if existing_space is None:
        raise NotFoundError("Workspace not found.")
    updated_space = await dashboard_repo.rename_space(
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


async def revert_create_space(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    snapshot: dict[str, object],
) -> None:
    space_id = require_str(snapshot, "space_id")
    spaces = await dashboard_repo.list_spaces(user_id)
    if len(spaces) <= 1:
        raise ValidationError("Cannot undo workspace creation when only one workspace exists.")
    await dashboard_repo.delete_space(user_id=user_id, space_id=space_id)


async def revert_rename_space(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    snapshot: dict[str, object],
) -> None:
    space_id = require_str(snapshot, "space_id")
    previous_name = require_str(snapshot, "previous_name", max_length=40)
    restored = await dashboard_repo.rename_space(
        user_id=user_id,
        space_id=space_id,
        name=previous_name,
    )
    if restored is None:
        raise NotFoundError("Workspace not found.")


async def revert_delete_space(
    *,
    dashboard_repo: DashboardRepository,
    trigger_repo: TriggerRepository,
    user_id: str,
    snapshot: dict[str, object],
) -> None:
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
    await dashboard_repo.create_space(
        space_id=space.id,
        user_id=user_id,
        name=space.name,
        position=space.position,
        created_at=space.created_at,
    )
    for card in cards:
        await dashboard_repo.create_card(card)
    for trigger in triggers:
        await trigger_repo.create_trigger(trigger)
