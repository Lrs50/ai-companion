import uuid
from datetime import UTC, datetime, timedelta

import pytest

from ai_companion.domain.actions import to_public_action
from ai_companion.domain.dashboard import CardConfig, ChecklistItem, DashboardCard
from ai_companion.domain.errors import ValidationError
from ai_companion.domain.triggers import (
    CreateTriggerRequest,
    TriggerSchedule,
)
from tests.companion_brain_fixtures import UnitContext

pytest_plugins = ["tests.companion_brain_fixtures"]

BASE_NOW = datetime(2026, 6, 15, 14, 30, tzinfo=UTC)


async def test_action_service_destructive_stage_cancel_confirm_and_undo(ctx: UnitContext) -> None:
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

    # Cannot stage delete_space when only 1 workspace exists
    with pytest.raises(ValidationError):
        await ctx.action_service.execute_or_stage(
            user_id=ctx.user.id,
            thread_id=thread.id,
            action_type="delete_space",
            params={"space_id": home_space.id},
            now=BASE_NOW,
        )

    project_space = await ctx.dashboard_repo.create_space(
        space_id=str(uuid.uuid4()),
        user_id=ctx.user.id,
        name="Project Alpha",
        position=1,
        created_at=BASE_NOW,
    )
    card_a = await ctx.dashboard_repo.create_card(
        DashboardCard(
            id=str(uuid.uuid4()),
            user_id=ctx.user.id,
            space_id=project_space.id,
            widget_id="core.checklist",
            x=0,
            y=0,
            w=4,
            h=4,
            config=CardConfig(
                title="Launch Tasks",
                items=[ChecklistItem(id="l1", text="Ship release", done=False)],
            ),
            created_at=BASE_NOW,
            updated_at=BASE_NOW,
        )
    )
    card_b = await ctx.dashboard_repo.create_card(
        DashboardCard(
            id=str(uuid.uuid4()),
            user_id=ctx.user.id,
            space_id=project_space.id,
            widget_id="core.note",
            x=4,
            y=0,
            w=4,
            h=3,
            config=CardConfig(title="Specs", content="Important details"),
            created_at=BASE_NOW,
            updated_at=BASE_NOW,
        )
    )
    trig_a = await ctx.trigger_service.create_trigger(
        user_id=ctx.user.id,
        card_id=card_a.id,
        payload=CreateTriggerRequest(
            label="Launch deadline",
            item_ref="Ship release",
            trigger_kind="unchecked_by",
            schedule=TriggerSchedule(time_hhmm="17:00"),
            importance="high",
        ),
        now=BASE_NOW,
    )
    trig_b = await ctx.trigger_service.create_trigger(
        user_id=ctx.user.id,
        card_id=card_b.id,
        payload=CreateTriggerRequest(
            label="Review specs",
            trigger_kind="interval",
            schedule=TriggerSchedule(interval_minutes=120),
        ),
        now=BASE_NOW + timedelta(seconds=1),
    )

    # Stage delete_space -> cancel leaves everything untouched
    staged_cancel = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="delete_space",
        params={"space_id": project_space.id},
        now=BASE_NOW,
    )
    assert staged_cancel.status == "pending"
    assert staged_cancel.is_destructive is True
    assert to_public_action(staged_cancel).can_undo is False
    assert await ctx.dashboard_repo.get_space(ctx.user.id, project_space.id) is not None

    cancelled = await ctx.action_service.cancel_action(
        user_id=ctx.user.id,
        action_id=staged_cancel.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    assert cancelled.status == "cancelled"
    assert await ctx.dashboard_repo.get_space(ctx.user.id, project_space.id) is not None
    with pytest.raises(ValidationError):
        await ctx.action_service.confirm_action(
            user_id=ctx.user.id,
            action_id=staged_cancel.id,
            now=BASE_NOW + timedelta(seconds=2),
        )

    # Stage delete_space -> confirm deletes space + cards + triggers -> undo restores all
    staged_del_space = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="delete_space",
        params={"space_id": project_space.id},
        now=BASE_NOW,
    )
    confirmed_del_space = await ctx.action_service.confirm_action(
        user_id=ctx.user.id,
        action_id=staged_del_space.id,
        now=BASE_NOW + timedelta(seconds=2),
    )
    assert confirmed_del_space.status == "applied"
    assert to_public_action(confirmed_del_space).can_undo is True
    assert await ctx.dashboard_repo.get_space(ctx.user.id, project_space.id) is None
    assert await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=card_a.id) is None
    assert await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=card_b.id) is None
    assert await ctx.trigger_repo.get_trigger(user_id=ctx.user.id, trigger_id=trig_a.id) is None
    assert await ctx.trigger_repo.get_trigger(user_id=ctx.user.id, trigger_id=trig_b.id) is None

    reverted_del_space = await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=confirmed_del_space.id,
        now=BASE_NOW + timedelta(seconds=3),
    )
    assert reverted_del_space.status == "reverted"
    restored_project = await ctx.dashboard_repo.get_space(ctx.user.id, project_space.id)
    assert restored_project is not None and restored_project.name == "Project Alpha"
    restored_cards = await ctx.dashboard_repo.list_cards(
        user_id=ctx.user.id,
        space_id=project_space.id,
    )
    assert {c.id for c in restored_cards} == {card_a.id, card_b.id}
    restored_card_a = next(c for c in restored_cards if c.id == card_a.id)
    assert restored_card_a.config.items is not None
    assert restored_card_a.config.items[0].text == "Ship release"
    restored_triggers_a = await ctx.trigger_repo.list_triggers_for_card(
        user_id=ctx.user.id,
        card_id=card_a.id,
    )
    restored_triggers_b = await ctx.trigger_repo.list_triggers_for_card(
        user_id=ctx.user.id,
        card_id=card_b.id,
    )
    assert [t.id for t in restored_triggers_a] == [trig_a.id]
    assert restored_triggers_a[0].label == "Launch deadline"
    assert [t.id for t in restored_triggers_b] == [trig_b.id]

    # Stage delete_card -> confirm deletes card + its triggers -> undo restores card + triggers
    staged_del_card = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="delete_card",
        params={"card_id": card_a.id},
        now=BASE_NOW,
    )
    assert staged_del_card.status == "pending"
    assert await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=card_a.id) is not None

    confirmed_del_card = await ctx.action_service.confirm_action(
        user_id=ctx.user.id,
        action_id=staged_del_card.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    assert confirmed_del_card.status == "applied"
    assert await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=card_a.id) is None
    assert await ctx.trigger_repo.get_trigger(user_id=ctx.user.id, trigger_id=trig_a.id) is None

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=confirmed_del_card.id,
        now=BASE_NOW + timedelta(seconds=2),
    )
    assert await ctx.dashboard_repo.get_card(user_id=ctx.user.id, card_id=card_a.id) is not None
    restored_card_triggers = await ctx.trigger_repo.list_triggers_for_card(
        user_id=ctx.user.id,
        card_id=card_a.id,
    )
    assert [t.id for t in restored_card_triggers] == [trig_a.id]

    # Stage clear_memory -> confirm clears -> undo restores
    await ctx.memory_repo.upsert_memory(
        user_id=ctx.user.id,
        category="goals",
        content_md="- Run a 10k",
        updated_at=BASE_NOW,
    )
    staged_clear_mem = await ctx.action_service.execute_or_stage(
        user_id=ctx.user.id,
        thread_id=thread.id,
        action_type="clear_memory",
        params={"category": "goals"},
        now=BASE_NOW,
    )
    assert staged_clear_mem.status == "pending"
    assert await ctx.memory_repo.get_memory(user_id=ctx.user.id, category="goals") is not None

    confirmed_clear_mem = await ctx.action_service.confirm_action(
        user_id=ctx.user.id,
        action_id=staged_clear_mem.id,
        now=BASE_NOW + timedelta(seconds=1),
    )
    assert confirmed_clear_mem.status == "applied"
    assert await ctx.memory_repo.get_memory(user_id=ctx.user.id, category="goals") is None

    await ctx.action_service.undo_action(
        user_id=ctx.user.id,
        action_id=confirmed_clear_mem.id,
        now=BASE_NOW + timedelta(seconds=2),
    )
    restored_goal_mem = await ctx.memory_repo.get_memory(user_id=ctx.user.id, category="goals")
    assert restored_goal_mem is not None
    assert restored_goal_mem.content_md == "- Run a 10k"
