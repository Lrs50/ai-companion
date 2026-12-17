import uuid
from datetime import UTC, datetime, timedelta

import pytest
from tests.companion_brain_fixtures import UnitContext

from ai_companion.domain.actions import to_public_action
from ai_companion.domain.dashboard import CardConfig, ChecklistItem, DashboardCard
from ai_companion.domain.errors import ValidationError
from ai_companion.domain.triggers import (
    CreateTriggerRequest,
    TriggerSchedule,
)

pytest_plugins = ["tests.companion_brain_fixtures"]

BASE_NOW = datetime(2026, 6, 15, 14, 30, tzinfo=UTC)


async def test_action_service_non_destructive_apply_and_undo_all_types(ctx: UnitContext) -> None:
    thread = await ctx.chat_repo.get_or_create_quick_chat_thread(
        user_id=ctx.user.id,
        now=BASE_NOW,
    )
    home_space = await ctx.dashboard_repo.create_space(
        space_id=str(uuid.uuid4()),
        user_id=ctx.user.id,
        name="Home",
        position=0,
        created_at=BASE_NOW,
    )

    # 1. create_space -> undo deletes it
    create_space_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="create_space",
        params={"name": "Work"},
        now=BASE_NOW,
    )
    assert create_space_action.status == "applied"
    assert create_space_action.is_destructive is False
    assert to_public_action(create_space_action).can_undo is True
    work_space_id = str(create_space_action.undo_snapshot["space_id"])
    assert await ctx.dashboard_repo.get_space(ctx.user.id, work_space_id) is not None

    reverted_create_space = await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=create_space_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    assert reverted_create_space.status == "reverted"
    assert to_public_action(reverted_create_space).can_undo is False
    assert await ctx.dashboard_repo.get_space(ctx.user.id, work_space_id) is None

    with pytest.raises(ValidationError):
        await ctx.action_service.undo_action(
            user_id=ctx.user.id,
            action_id=create_space_action.id,
            now=BASE_NOW + timedelta(seconds=2),
        )

    # 2. rename_space -> undo restores original name
    rename_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="rename_space",
        params={"space_id": home_space.id, "name": "Sanctuary"},
        now=BASE_NOW,
    )
    assert rename_action.status == "applied"
    renamed = await ctx.dashboard_repo.get_space(ctx.user.id, home_space.id)
    assert renamed is not None and renamed.name == "Sanctuary"

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=rename_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    restored_space = await ctx.dashboard_repo.get_space(ctx.user.id, home_space.id)
    assert restored_space is not None and restored_space.name == "Home"

    # 3. create_card -> undo deletes card
    create_card_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="create_card",
        params={
            "space_id": home_space.id,
            "widget_id": "core.note",
            "title": "Scratchpad",
            "content": "Initial draft",
            "x": 0,
            "y": 0,
            "w": 4,
            "h": 3,
        },
        now=BASE_NOW,
    )
    assert create_card_action.status == "applied"
    temp_card_id = str(create_card_action.undo_snapshot["card_id"])
    assert await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=temp_card_id) is not None

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=create_card_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    assert await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=temp_card_id) is None

    # Create a persistent note card + secondary space for update_card & move_card
    second_space = await ctx.dashboard_repo.create_space(
        space_id=str(uuid.uuid4()),
        user_id=ctx.user.id,
        name="Studio",
        position=1,
        created_at=BASE_NOW,
    )
    note_card = await ctx.dashboard_repo.create_card(
        DashboardCard(
            id=str(uuid.uuid4()),
            user_id=ctx.user.id,
            space_id=home_space.id,
            widget_id="core.note",
            x=0,
            y=0,
            w=4,
            h=3,
            config=CardConfig(title="Reading List", content="Dune"),
            created_at=BASE_NOW,
            updated_at=BASE_NOW,
        )
    )

    # 4. update_card -> undo restores content & coords
    update_card_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="update_card",
        params={"card_id": note_card.id, "title": "Books", "content": "Dune\nHyperion", "x": 2},
        now=BASE_NOW,
    )
    assert update_card_action.status == "applied"
    updated_note = await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=note_card.id)
    assert updated_note is not None
    assert updated_note.config.title == "Books"
    assert updated_note.config.content == "Dune\nHyperion"
    assert updated_note.x == 2

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=update_card_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    reverted_note = await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=note_card.id)
    assert reverted_note is not None
    assert reverted_note.config.title == "Reading List"
    assert reverted_note.config.content == "Dune"
    assert reverted_note.x == 0

    # 5. move_card (same-space + cross-space with attached trigger) -> undo restores
    attached_trigger = await ctx.trigger_service.create_trigger(
        user_id=ctx.user.id,
        card_id=note_card.id,
        payload=CreateTriggerRequest(
            label="Evening reading",
            trigger_kind="time_of_day",
            schedule=TriggerSchedule(time_hhmm="21:30"),
        ),
        now=BASE_NOW,
    )
    move_same_space = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="move_card",
        params={"card_id": note_card.id, "x": 4, "y": 2, "w": 6, "h": 4},
        now=BASE_NOW,
    )
    moved_same = await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=note_card.id)
    assert moved_same is not None and (moved_same.x, moved_same.y, moved_same.w, moved_same.h) == (
        4,
        2,
        6,
        4,
    )
    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=move_same_space.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    restored_same = await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=note_card.id)
    assert restored_same is not None and (
        restored_same.x,
        restored_same.y,
        restored_same.w,
        restored_same.h,
    ) == (0, 0, 4, 3)

    move_cross_space = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="move_card",
        params={"card_id": note_card.id, "target_space_id": second_space.id, "x": 1, "y": 1},
        now=BASE_NOW,
    )
    moved_cross = await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=note_card.id)
    assert moved_cross is not None and moved_cross.space_id == second_space.id
    triggers_after_move = await ctx.trigger_repo.list_triggers_for_card(
        user_id=ctx.user.id,
        card_id=note_card.id,
    )
    assert [t.id for t in triggers_after_move] == [attached_trigger.id]

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=move_cross_space.id,
        now=BASE_NOW + timedelta(seconds=2),
    )
    restored_cross = await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=note_card.id)
    assert restored_cross is not None
    assert restored_cross.space_id == home_space.id
    assert (restored_cross.x, restored_cross.y) == (0, 0)
    triggers_after_undo = await ctx.trigger_repo.list_triggers_for_card(
        user_id=ctx.user.id,
        card_id=note_card.id,
    )
    assert [t.id for t in triggers_after_undo] == [attached_trigger.id]

    # 6. add_checklist_item & toggle_checklist_item -> undo removes / flips done back
    checklist_card = await ctx.dashboard_repo.create_card(
        DashboardCard(
            id=str(uuid.uuid4()),
            user_id=ctx.user.id,
            space_id=home_space.id,
            widget_id="core.checklist",
            x=4,
            y=0,
            w=4,
            h=4,
            config=CardConfig(
                title="Errands",
                items=[ChecklistItem(id="item-1", text="Post letter", done=False)],
            ),
            created_at=BASE_NOW,
            updated_at=BASE_NOW,
        )
    )
    add_item_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="add_checklist_item",
        params={"card_id": checklist_card.id, "text": "Water plants"},
        now=BASE_NOW,
    )
    after_add = await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=checklist_card.id)
    assert after_add is not None and after_add.config.items is not None
    assert [item.text for item in after_add.config.items] == ["Post letter", "Water plants"]

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=add_item_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    after_add_undo = await ctx.dashboard_repo.get_card(
        user_id=ctx.user.id,
        card_id=checklist_card.id,
    )
    assert after_add_undo is not None and after_add_undo.config.items is not None
    assert [item.text for item in after_add_undo.config.items] == ["Post letter"]

    toggle_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="toggle_checklist_item",
        params={"card_id": checklist_card.id, "text": "Post letter"},
        now=BASE_NOW,
    )
    after_toggle = await ctx.dashboard_repo.get_card(
        user_id=ctx.user.id,
        card_id=checklist_card.id,
    )
    assert after_toggle is not None and after_toggle.config.items is not None
    assert after_toggle.config.items[0].done is True

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=toggle_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    after_toggle_undo = await ctx.dashboard_repo.get_card(
        user_id=ctx.user.id,
        card_id=checklist_card.id,
    )
    assert after_toggle_undo is not None and after_toggle_undo.config.items is not None
    assert after_toggle_undo.config.items[0].done is False

    # 7. upsert_memory -> undo deletes newly created category AND restores previous markdown
    new_mem_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="upsert_memory",
        params={"category": "Tea Notes", "content_md": "- Likes oolong"},
        now=BASE_NOW,
    )
    saved_mem = await ctx.memory_repo.get_memory(user_id=ctx.user.id, category="tea_notes")
    assert saved_mem is not None and saved_mem.content_md == "- Likes oolong"

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=new_mem_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    assert await ctx.memory_repo.get_memory(user_id=ctx.user.id, category="tea_notes") is None

    await ctx.memory_repo.upsert_memory(
        user_id=ctx.user.id,
        category="profile",
        content_md="Original bio",
        updated_at=BASE_NOW,
    )
    update_mem_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="upsert_memory",
        params={"category": "profile", "content_md": "Updated bio"},
        now=BASE_NOW + timedelta(seconds=2),
    )
    updated_mem = await ctx.memory_repo.get_memory(user_id=ctx.user.id, category="profile")
    assert updated_mem is not None and updated_mem.content_md == "Updated bio"

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=update_mem_action.id,
        now=BASE_NOW + timedelta(seconds=3),
    )
    restored_mem = await ctx.memory_repo.get_memory(user_id=ctx.user.id, category="profile")
    assert restored_mem is not None and restored_mem.content_md == "Original bio"

    # 8. add_trigger, update_trigger, delete_trigger -> undo reverts each cleanly
    add_trig_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="add_trigger",
        params={
            "card_id": checklist_card.id,
            "label": "Check errands",
            "trigger_kind": "unchecked_by",
            "time_hhmm": "18:00",
            "importance": "normal",
        },
        now=BASE_NOW,
    )
    new_trig_id = str(add_trig_action.undo_snapshot["trigger_id"])
    assert (
        await ctx.trigger_repo.get_trigger(user_id=ctx.user.id, trigger_id=new_trig_id) is not None
    )

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=add_trig_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    assert await ctx.trigger_repo.get_trigger(user_id=ctx.user.id, trigger_id=new_trig_id) is None

    upd_trig_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="update_trigger",
        params={
            "trigger_id": attached_trigger.id,
            "label": "Late reading",
            "time_hhmm": "22:15",
            "importance": "high",
            "enabled": False,
        },
        now=BASE_NOW,
    )
    changed_trig = await ctx.trigger_repo.get_trigger(
        user_id=ctx.user.id,
        trigger_id=attached_trigger.id,
    )
    assert changed_trig is not None
    assert changed_trig.label == "Late reading"
    assert changed_trig.schedule.time_hhmm == "22:15"
    assert changed_trig.enabled is False

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=upd_trig_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    reverted_trig = await ctx.trigger_repo.get_trigger(
        user_id=ctx.user.id,
        trigger_id=attached_trigger.id,
    )
    assert reverted_trig is not None
    assert reverted_trig.label == "Evening reading"
    assert reverted_trig.schedule.time_hhmm == "21:30"
    assert reverted_trig.enabled is True

    del_trig_action = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="delete_trigger",
        params={"trigger_id": attached_trigger.id},
        now=BASE_NOW,
    )
    assert (
        await ctx.trigger_repo.get_trigger(user_id=ctx.user.id, trigger_id=attached_trigger.id)
        is None
    )

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=del_trig_action.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    restored_trig = await ctx.trigger_repo.get_trigger(
        user_id=ctx.user.id,
        trigger_id=attached_trigger.id,
    )
    assert restored_trig is not None
    assert restored_trig.label == "Evening reading"
    assert restored_trig.card_id == note_card.id
