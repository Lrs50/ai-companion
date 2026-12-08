import uuid
from datetime import datetime

from ai_companion.domain.dashboard import (
    CardConfig,
    ChecklistItem,
    DashboardCard,
    DashboardRepository,
    default_card_config,
)
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.triggers import CardTrigger, TriggerRepository
from ai_companion.services.actions.parsing import (
    normalize_memory_category,
    optional_bool,
    optional_int,
    optional_str,
    parse_checklist_items,
    parse_widget_id,
    require_str,
    validate_card_bounds,
)


async def stage_delete_card(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    params: dict[str, object],
) -> tuple[str, dict[str, object]]:
    card_id = require_str(params, "card_id")
    card = await dashboard_repo.get_card(user_id=user_id, card_id=card_id)
    if card is None:
        raise NotFoundError("Card not found.")
    title = card.config.title or card.widget_id
    return f'Delete card "{title}"?', {"card_id": card.id}


async def apply_delete_card(
    *,
    dashboard_repo: DashboardRepository,
    trigger_repo: TriggerRepository,
    user_id: str,
    params: dict[str, object],
) -> tuple[str, dict[str, object]]:
    card_id = require_str(params, "card_id")
    target_card = await dashboard_repo.get_card(user_id=user_id, card_id=card_id)
    if target_card is None:
        raise NotFoundError("Card not found.")
    card_triggers = await trigger_repo.list_triggers_for_card(
        user_id=user_id,
        card_id=target_card.id,
    )
    undo_snapshot: dict[str, object] = {
        "card": target_card.model_dump(mode="json"),
        "triggers": [trigger.model_dump(mode="json") for trigger in card_triggers],
    }
    await dashboard_repo.delete_card(user_id=user_id, card_id=target_card.id)
    title = target_card.config.title or target_card.widget_id
    return f'Deleted card "{title}"', undo_snapshot


async def apply_create_card(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    params: dict[str, object],
    now: datetime,
) -> tuple[str, dict[str, object], dict[str, object]]:
    space_id_opt = optional_str(params, "space_id")
    if space_id_opt:
        space = await dashboard_repo.get_space(user_id, space_id_opt)
        if space is None:
            raise NotFoundError("Workspace not found.")
    else:
        spaces = await dashboard_repo.list_spaces(user_id)
        if not spaces:
            raise NotFoundError("Workspace not found.")
        space = spaces[0]

    widget_id = parse_widget_id(params.get("widget_id"))
    existing_cards = await dashboard_repo.list_cards(
        user_id=user_id,
        space_id=space.id,
    )
    default_y = max((card.y + card.h for card in existing_cards), default=0)
    x = optional_int(params, "x")
    y = optional_int(params, "y")
    w = optional_int(params, "w")
    h = optional_int(params, "h")
    final_x = x if x is not None else 0
    final_y = y if y is not None else min(default_y, 200)
    final_w = w if w is not None else 4
    final_h = h if h is not None else 3
    validate_card_bounds(x=final_x, y=final_y, w=final_w, h=final_h)

    raw_config = params.get("config")
    config_source: dict[str, object] = dict(raw_config) if isinstance(raw_config, dict) else {}
    title = optional_str(params, "title", max_length=80) or optional_str(
        config_source, "title", max_length=80
    )
    content = params.get("content") if "content" in params else config_source.get("content")
    if content is not None and not isinstance(content, str):
        raise ValidationError("Card content must be a string.")
    raw_items = params.get("items") if "items" in params else config_source.get("items")
    items = parse_checklist_items(raw_items) if raw_items is not None else None
    raw_category = optional_str(params, "category", max_length=64) or optional_str(
        config_source, "category", max_length=64
    )
    category = normalize_memory_category(raw_category) if raw_category else None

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
    created_card = await dashboard_repo.create_card(card)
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


async def apply_update_card(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    params: dict[str, object],
    now: datetime,
) -> tuple[str, dict[str, object], dict[str, object]]:
    card_id = require_str(params, "card_id")
    existing_card = await dashboard_repo.get_card(user_id=user_id, card_id=card_id)
    if existing_card is None:
        raise NotFoundError("Card not found.")

    next_x = optional_int(params, "x")
    next_y = optional_int(params, "y")
    next_w = optional_int(params, "w")
    next_h = optional_int(params, "h")
    final_x = next_x if next_x is not None else existing_card.x
    final_y = next_y if next_y is not None else existing_card.y
    final_w = next_w if next_w is not None else existing_card.w
    final_h = next_h if next_h is not None else existing_card.h
    validate_card_bounds(x=final_x, y=final_y, w=final_w, h=final_h)

    raw_config = params.get("config")
    config_patch: dict[str, object] = dict(raw_config) if isinstance(raw_config, dict) else {}
    next_title = existing_card.config.title
    if "title" in params:
        next_title = optional_str(params, "title", max_length=80) or None
    elif "title" in config_patch:
        next_title = optional_str(config_patch, "title", max_length=80) or None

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
        next_items = parse_checklist_items(params.get("items"))
    elif "items" in config_patch and config_patch.get("items") is not None:
        next_items = parse_checklist_items(config_patch.get("items"))

    next_category = existing_card.config.category
    if "category" in params:
        cat_val = optional_str(params, "category", max_length=64)
        next_category = normalize_memory_category(cat_val) if cat_val else None
    elif "category" in config_patch:
        cat_val = optional_str(config_patch, "category", max_length=64)
        next_category = normalize_memory_category(cat_val) if cat_val else None

    next_config = CardConfig(
        title=next_title,
        content=next_content,
        items=next_items,
        category=next_category,
    )
    undo_snapshot: dict[str, object] = {"card": existing_card.model_dump(mode="json")}
    updated_card = await dashboard_repo.update_card(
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


async def apply_move_card(
    *,
    dashboard_repo: DashboardRepository,
    trigger_repo: TriggerRepository,
    user_id: str,
    params: dict[str, object],
    now: datetime,
) -> tuple[str, dict[str, object], dict[str, object]]:
    card_id = require_str(params, "card_id")
    existing_card = await dashboard_repo.get_card(user_id=user_id, card_id=card_id)
    if existing_card is None:
        raise NotFoundError("Card not found.")

    target_space_id = (
        optional_str(params, "target_space_id")
        or optional_str(params, "space_id")
        or existing_card.space_id
    )
    next_x = optional_int(params, "x")
    next_y = optional_int(params, "y")
    next_w = optional_int(params, "w")
    next_h = optional_int(params, "h")
    final_x = next_x if next_x is not None else existing_card.x
    final_y = next_y if next_y is not None else existing_card.y
    final_w = next_w if next_w is not None else existing_card.w
    final_h = next_h if next_h is not None else existing_card.h
    validate_card_bounds(x=final_x, y=final_y, w=final_w, h=final_h)

    card_triggers = await trigger_repo.list_triggers_for_card(
        user_id=user_id,
        card_id=existing_card.id,
    )
    undo_snapshot: dict[str, object] = {
        "card": existing_card.model_dump(mode="json"),
        "triggers": [trigger.model_dump(mode="json") for trigger in card_triggers],
    }
    label = existing_card.config.title or existing_card.widget_id

    if target_space_id != existing_card.space_id:
        target_space = await dashboard_repo.get_space(user_id, target_space_id)
        if target_space is None:
            raise NotFoundError("Target workspace not found.")
        await dashboard_repo.delete_card(user_id=user_id, card_id=existing_card.id)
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
        await dashboard_repo.create_card(moved_card)
        for trigger in card_triggers:
            await trigger_repo.create_trigger(trigger)
        summary = f'Moved card "{label}" to "{target_space.name}"'
    else:
        await dashboard_repo.update_card(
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


async def apply_add_checklist_item(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    params: dict[str, object],
    now: datetime,
) -> tuple[str, dict[str, object], dict[str, object]]:
    card_id = require_str(params, "card_id")
    text = require_str(params, "text", max_length=240)
    done = optional_bool(params, "done") or False
    existing_card = await dashboard_repo.get_card(user_id=user_id, card_id=card_id)
    if existing_card is None:
        raise NotFoundError("Card not found.")
    if existing_card.widget_id != "core.checklist":
        raise ValidationError("Target card is not a checklist.")

    undo_snapshot: dict[str, object] = {"card": existing_card.model_dump(mode="json")}
    new_item = ChecklistItem(id=str(uuid.uuid4()), text=text, done=done)
    updated_items = [*(existing_card.config.items or []), new_item]
    updated_config = existing_card.config.model_copy(update={"items": updated_items})
    await dashboard_repo.update_card(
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


async def apply_toggle_checklist_item(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    params: dict[str, object],
    now: datetime,
) -> tuple[str, dict[str, object], dict[str, object]]:
    card_id = require_str(params, "card_id")
    item_id = optional_str(params, "item_id")
    item_text = optional_str(params, "item_text") or optional_str(params, "text")
    explicit_done = optional_bool(params, "done")
    if not item_id and not item_text:
        raise ValidationError("Provide 'item_id' or 'text' to identify the checklist item.")

    existing_card = await dashboard_repo.get_card(user_id=user_id, card_id=card_id)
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

    undo_snapshot: dict[str, object] = {"card": existing_card.model_dump(mode="json")}
    target_item = items[target_index]
    next_done = explicit_done if explicit_done is not None else (not target_item.done)
    items[target_index] = target_item.model_copy(update={"done": next_done})
    updated_config = existing_card.config.model_copy(update={"items": items})
    await dashboard_repo.update_card(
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


async def revert_create_card(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    snapshot: dict[str, object],
) -> None:
    card_id = require_str(snapshot, "card_id")
    await dashboard_repo.delete_card(user_id=user_id, card_id=card_id)


async def revert_card_state(
    *,
    dashboard_repo: DashboardRepository,
    user_id: str,
    snapshot: dict[str, object],
    now: datetime,
) -> None:
    prev_card = DashboardCard.model_validate(snapshot.get("card"))
    updated = await dashboard_repo.update_card(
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


async def revert_move_card(
    *,
    dashboard_repo: DashboardRepository,
    trigger_repo: TriggerRepository,
    user_id: str,
    snapshot: dict[str, object],
    now: datetime,
) -> None:
    prev_card = DashboardCard.model_validate(snapshot.get("card"))
    current_card = await dashboard_repo.get_card(
        user_id=user_id,
        card_id=prev_card.id,
    )
    if current_card is None:
        raise NotFoundError("Card no longer exists to restore.")
    if current_card.space_id != prev_card.space_id:
        prev_space = await dashboard_repo.get_space(user_id, prev_card.space_id)
        if prev_space is None:
            raise ValidationError("Original workspace no longer exists.")
        current_triggers = await trigger_repo.list_triggers_for_card(
            user_id=user_id,
            card_id=current_card.id,
        )
        await dashboard_repo.delete_card(user_id=user_id, card_id=current_card.id)
        await dashboard_repo.create_card(prev_card.model_copy(update={"updated_at": now}))
        for trigger in current_triggers:
            await trigger_repo.create_trigger(trigger)
    else:
        await dashboard_repo.update_card(
            user_id=user_id,
            card_id=prev_card.id,
            x=prev_card.x,
            y=prev_card.y,
            w=prev_card.w,
            h=prev_card.h,
            config=prev_card.config,
            updated_at=now,
        )


async def revert_delete_card(
    *,
    dashboard_repo: DashboardRepository,
    trigger_repo: TriggerRepository,
    user_id: str,
    snapshot: dict[str, object],
) -> None:
    prev_card = DashboardCard.model_validate(snapshot.get("card"))
    target_space = await dashboard_repo.get_space(user_id, prev_card.space_id)
    if target_space is None:
        raise ValidationError("Cannot restore card because its workspace no longer exists.")
    await dashboard_repo.create_card(prev_card)
    raw_triggers = snapshot.get("triggers")
    if isinstance(raw_triggers, list):
        for item in raw_triggers:
            trigger = CardTrigger.model_validate(item)
            await trigger_repo.create_trigger(trigger)
