import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ai_companion.adapters.companions import FileCompanionCatalog
from ai_companion.domain.companion import (
    build_companion_system_prompt,
    choose_thinking_level,
    should_suggest_full_chat,
)
from ai_companion.domain.dashboard import CardConfig, ChecklistItem, DashboardCard
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.memory import UserMemory
from ai_companion.domain.triggers import (
    CardTrigger,
    CreateTriggerRequest,
    TriggerSchedule,
    UpdateTriggerRequest,
    is_trigger_due,
    validate_trigger_schedule,
)
from ai_companion.services.tools import get_core_tool_schemas
from tests.companion_brain_fixtures import UnitContext

pytest_plugins = ["tests.companion_brain_fixtures"]

REPO_COMPANION_DIR = Path(__file__).resolve().parents[2] / "companion"
BASE_NOW = datetime(2026, 6, 15, 14, 30, tzinfo=UTC)


def test_file_companion_catalog_discovers_nebi_and_resolves_assets() -> None:
    catalog = FileCompanionCatalog(REPO_COMPANION_DIR)

    summaries = catalog.list_companions()
    nebi_summary = next((item for item in summaries if item.id == "nebi"), None)
    assert nebi_summary is not None
    assert nebi_summary.name == "Nebi"
    assert nebi_summary.asset_base_url == "/api/companions/nebi/assets"

    profile = catalog.get_companion("nebi")
    assert profile is not None
    assert profile.id == "nebi"
    assert profile.name == "Nebi"
    assert profile.personality_md.strip() != ""
    assert profile.manifest_json["name"] == "Nebi"

    idle_path = catalog.resolve_asset_path("nebi", "idle.png")
    portrait_path = catalog.resolve_asset_path("nebi", "portraits/idle.png")
    assert idle_path is not None
    assert portrait_path is not None
    assert Path(idle_path).is_file()
    assert Path(portrait_path).is_file()
    assert idle_path.endswith("/companion/nebi/assets/idle.png")
    assert portrait_path.endswith("/companion/nebi/assets/portraits/idle.png")


def test_file_companion_catalog_blocks_path_traversal_and_invalid_ids() -> None:
    catalog = FileCompanionCatalog(REPO_COMPANION_DIR)

    assert catalog.resolve_asset_path("nebi", "../../pyproject.toml") is None
    assert catalog.resolve_asset_path("nebi", "../manifest.json") is None
    assert catalog.resolve_asset_path("nebi", "../personality.md") is None
    assert catalog.resolve_asset_path("nebi", "/etc/passwd") is None
    assert catalog.resolve_asset_path("nebi", "\\Windows\\win.ini") is None
    assert catalog.resolve_asset_path("nebi", "") is None
    assert catalog.resolve_asset_path("nebi", "does_not_exist.png") is None

    for bad_id in ("../nebi", "nebi/assets", "nebi..evil", "", "unknown_pack"):
        assert catalog.get_companion(bad_id) is None
        assert catalog.resolve_asset_path(bad_id, "idle.png") is None


def test_build_companion_system_prompt_and_surface_guidance() -> None:
    catalog = FileCompanionCatalog(REPO_COMPANION_DIR)
    nebi = catalog.get_companion("nebi")
    assert nebi is not None

    memories = [
        UserMemory(
            user_id="u1",
            category="preferences",
            content_md="- Prefers jasmine tea\n- Works late evenings",
            updated_at=BASE_NOW,
        ),
        UserMemory(
            user_id="u1",
            category="empty_cat",
            content_md="   ",
            updated_at=BASE_NOW,
        ),
    ]
    spaces_summary = '- Workspace "Home" (space_id=s1)\n  - Card "Groceries"'

    speech_prompt = build_companion_system_prompt(
        companion=nebi,
        display_name="Alice",
        memories=memories,
        spaces_summary=spaces_summary,
        now=BASE_NOW,
        surface="speech_box",
        web_search_enabled=True,
    )
    chat_prompt = build_companion_system_prompt(
        companion=nebi,
        display_name="Alice",
        memories=memories,
        spaces_summary=spaces_summary,
        now=BASE_NOW,
        surface="chat_page",
        web_search_enabled=False,
    )

    assert nebi.personality_md.strip() in speech_prompt
    assert "Alice" in speech_prompt
    assert "Prefers jasmine tea" in speech_prompt
    assert "empty_cat" not in speech_prompt
    assert spaces_summary in speech_prompt

    assert speech_prompt != chat_prompt
    assert "Dashboard SpeechBox" in speech_prompt
    assert "full Chat page" in chat_prompt
    assert "Web search is enabled" in speech_prompt
    assert "Web search is disabled" in chat_prompt
    assert "## Natural Writing" in speech_prompt
    assert "## Natural Writing" in chat_prompt
    assert "Do not use em dashes" in speech_prompt
    assert "Reply in plain text only" in speech_prompt
    assert "Reply in plain text only" not in chat_prompt
    assert "Use light markdown only" in chat_prompt

    empty_prompt = build_companion_system_prompt(
        companion=nebi,
        display_name="Alice",
        memories=[],
        spaces_summary="",
        now=BASE_NOW,
        surface="speech_box",
        web_search_enabled=False,
    )
    assert "No saved memories yet." in empty_prompt
    assert "No spaces or cards yet." in empty_prompt


def test_choose_thinking_level_rules() -> None:
    assert (
        choose_thinking_level(
            surface="speech_box",
            message="Hey Nebi, what's on my list?",
            has_images=False,
            think_deeper=False,
        )
        == "off"
    )
    assert (
        choose_thinking_level(
            surface="speech_box",
            message="What is in this photo?",
            has_images=True,
            think_deeper=False,
        )
        == "low"
    )
    assert (
        choose_thinking_level(
            surface="speech_box",
            message="Can you compare these two tea options?",
            has_images=False,
            think_deeper=False,
        )
        == "low"
    )
    assert (
        choose_thinking_level(
            surface="chat_page",
            message="How does my evening look?",
            has_images=False,
            think_deeper=False,
        )
        == "low"
    )
    assert (
        choose_thinking_level(
            surface="speech_box",
            message="Quick check",
            has_images=False,
            think_deeper=True,
        )
        == "medium"
    )
    assert (
        choose_thinking_level(
            surface="chat_page",
            message="Quick check",
            has_images=False,
            think_deeper=True,
        )
        == "medium"
    )


def test_get_core_tool_schemas_respects_web_search_flag() -> None:
    with_web = get_core_tool_schemas(web_search_enabled=True)
    without_web = get_core_tool_schemas(web_search_enabled=False)

    assert len(with_web) == 23
    assert len(without_web) == 22
    assert "web_search" in {tool.name for tool in with_web}
    assert "web_search" not in {tool.name for tool in without_web}


def test_should_suggest_full_chat_heuristic() -> None:
    assert (
        should_suggest_full_chat(
            surface="chat_page",
            recent_user_turns=20,
            latest_user_message="x" * 500,
            reply_length=1000,
        )
        is False
    )
    assert (
        should_suggest_full_chat(
            surface="speech_box",
            recent_user_turns=1,
            latest_user_message="Hey Nebi!",
            reply_length=40,
        )
        is False
    )
    assert (
        should_suggest_full_chat(
            surface="speech_box",
            recent_user_turns=4,
            latest_user_message="x" * 239,
            reply_length=419,
        )
        is False
    )
    assert (
        should_suggest_full_chat(
            surface="speech_box",
            recent_user_turns=5,
            latest_user_message="Short message",
            reply_length=20,
        )
        is True
    )
    assert (
        should_suggest_full_chat(
            surface="speech_box",
            recent_user_turns=1,
            latest_user_message="x" * 240,
            reply_length=20,
        )
        is True
    )
    assert (
        should_suggest_full_chat(
            surface="speech_box",
            recent_user_turns=1,
            latest_user_message="Short question",
            reply_length=420,
        )
        is True
    )


def test_validate_trigger_schedule_and_is_trigger_due() -> None:
    validate_trigger_schedule("time_of_day", TriggerSchedule(time_hhmm="09:30"))
    validate_trigger_schedule(
        "unchecked_by",
        TriggerSchedule(time_hhmm="21:00", days_of_week=[0, 1, 2, 3, 4]),
    )
    validate_trigger_schedule("interval", TriggerSchedule(interval_minutes=60))

    with pytest.raises(ValidationError):
        validate_trigger_schedule("time_of_day", TriggerSchedule())
    with pytest.raises(ValidationError):
        validate_trigger_schedule("unchecked_by", TriggerSchedule(time_hhmm="25:00"))
    with pytest.raises(ValidationError):
        validate_trigger_schedule("time_of_day", TriggerSchedule(time_hhmm="9:00"))
    with pytest.raises(ValidationError):
        validate_trigger_schedule("interval", TriggerSchedule())
    with pytest.raises(ValidationError):
        validate_trigger_schedule(
            "time_of_day", TriggerSchedule(time_hhmm="09:00", days_of_week=[])
        )
    with pytest.raises(ValidationError):
        validate_trigger_schedule(
            "time_of_day",
            TriggerSchedule(time_hhmm="09:00", days_of_week=[7]),
        )

    # BASE_NOW is Monday 2026-06-15 14:30 UTC (weekday() == 0)
    monday_afternoon = BASE_NOW
    monday_morning = datetime(2026, 6, 15, 8, 0, tzinfo=UTC)

    tod_trigger = CardTrigger(
        id="t1",
        user_id="u1",
        card_id="c1",
        label="Morning standup",
        trigger_kind="time_of_day",
        schedule=TriggerSchedule(time_hhmm="09:00", days_of_week=[0]),
        importance="normal",
        enabled=True,
        last_fired_at=None,
        created_at=monday_morning,
    )
    assert is_trigger_due(tod_trigger, now=monday_morning) is False
    assert is_trigger_due(tod_trigger, now=monday_afternoon) is True
    assert (
        is_trigger_due(tod_trigger.model_copy(update={"enabled": False}), now=monday_afternoon)
        is False
    )
    assert (
        is_trigger_due(
            tod_trigger.model_copy(
                update={"last_fired_at": datetime(2026, 6, 15, 9, 5, tzinfo=UTC)}
            ),
            now=monday_afternoon,
        )
        is False
    )
    assert (
        is_trigger_due(
            tod_trigger.model_copy(
                update={"last_fired_at": datetime(2026, 6, 14, 9, 5, tzinfo=UTC)}
            ),
            now=monday_afternoon,
        )
        is True
    )
    # Tuesday (weekday 1) is not in days_of_week=[0]
    assert is_trigger_due(tod_trigger, now=monday_afternoon + timedelta(days=1)) is False

    unchecked_trigger = CardTrigger(
        id="t2",
        user_id="u1",
        card_id="c1",
        label="Take vitamins",
        item_ref="Vitamins",
        trigger_kind="unchecked_by",
        schedule=TriggerSchedule(time_hhmm="14:30"),
        importance="high",
        enabled=True,
        last_fired_at=None,
        created_at=monday_morning,
    )
    assert is_trigger_due(unchecked_trigger, now=monday_afternoon - timedelta(minutes=1)) is False
    assert is_trigger_due(unchecked_trigger, now=monday_afternoon) is True
    assert (
        is_trigger_due(
            unchecked_trigger.model_copy(update={"last_fired_at": monday_afternoon}),
            now=monday_afternoon + timedelta(minutes=10),
        )
        is False
    )

    interval_trigger = CardTrigger(
        id="t3",
        user_id="u1",
        card_id="c1",
        label="Hydrate",
        trigger_kind="interval",
        schedule=TriggerSchedule(interval_minutes=60),
        importance="low",
        enabled=True,
        last_fired_at=None,
        created_at=monday_morning,
    )
    assert is_trigger_due(interval_trigger, now=monday_afternoon) is True
    assert (
        is_trigger_due(
            interval_trigger.model_copy(
                update={"last_fired_at": monday_afternoon - timedelta(minutes=59)}
            ),
            now=monday_afternoon,
        )
        is False
    )
    assert (
        is_trigger_due(
            interval_trigger.model_copy(
                update={"last_fired_at": monday_afternoon - timedelta(minutes=60)}
            ),
            now=monday_afternoon,
        )
        is True
    )


async def test_trigger_service_multiple_triggers_and_isolation(ctx: UnitContext) -> None:
    space = await ctx.dashboard_repo.create_space(
        space_id=str(uuid.uuid4()),
        user_id=ctx.user.id,
        name="Home",
        position=0,
        created_at=BASE_NOW,
    )
    checklist_card = await ctx.dashboard_repo.create_card(
        DashboardCard(
            id=str(uuid.uuid4()),
            user_id=ctx.user.id,
            space_id=space.id,
            widget_id="core.checklist",
            x=0,
            y=0,
            w=4,
            h=4,
            config=CardConfig(
                title="Daily Routine",
                items=[ChecklistItem(id="i1", text="Take vitamins", done=False)],
            ),
            created_at=BASE_NOW,
            updated_at=BASE_NOW,
        )
    )

    t1 = await ctx.trigger_service.create_trigger(
        user_id=ctx.user.id,
        card_id=checklist_card.id,
        payload=CreateTriggerRequest(
            label="Vitamins evening check",
            item_ref="Take vitamins",
            trigger_kind="unchecked_by",
            schedule=TriggerSchedule(time_hhmm="20:00"),
            importance="high",
        ),
        now=BASE_NOW,
    )
    t2 = await ctx.trigger_service.create_trigger(
        user_id=ctx.user.id,
        card_id=checklist_card.id,
        payload=CreateTriggerRequest(
            label="Posture nudge",
            trigger_kind="interval",
            schedule=TriggerSchedule(interval_minutes=90),
            importance="low",
        ),
        now=BASE_NOW + timedelta(seconds=1),
    )

    card_triggers = await ctx.trigger_service.list_triggers_for_card(
        user_id=ctx.user.id,
        card_id=checklist_card.id,
    )
    assert [t.id for t in card_triggers] == [t1.id, t2.id]
    assert {t.trigger_kind for t in card_triggers} == {"unchecked_by", "interval"}

    updated = await ctx.trigger_service.update_trigger(
        user_id=ctx.user.id,
        trigger_id=t2.id,
        payload=UpdateTriggerRequest(
            label="Stretch break",
            enabled=False,
            schedule=TriggerSchedule(interval_minutes=45),
        ),
    )
    assert updated.label == "Stretch break"
    assert updated.enabled is False
    assert updated.schedule.interval_minutes == 45

    with pytest.raises(ValidationError):
        await ctx.trigger_service.create_trigger(
            user_id=ctx.user.id,
            card_id=checklist_card.id,
            payload=CreateTriggerRequest(
                label="Bad schedule",
                trigger_kind="time_of_day",
                schedule=TriggerSchedule(time_hhmm="99:99"),
            ),
            now=BASE_NOW,
        )

    with pytest.raises(NotFoundError):
        await ctx.trigger_service.list_triggers_for_card(
            user_id=ctx.other_user.id,
            card_id=checklist_card.id,
        )
    with pytest.raises(NotFoundError):
        await ctx.trigger_service.create_trigger(
            user_id=ctx.other_user.id,
            card_id=checklist_card.id,
            payload=CreateTriggerRequest(
                label="Intruder trigger",
                trigger_kind="interval",
                schedule=TriggerSchedule(interval_minutes=30),
            ),
            now=BASE_NOW,
        )
    with pytest.raises(NotFoundError):
        await ctx.trigger_service.delete_trigger(
            user_id=ctx.other_user.id,
            trigger_id=t1.id,
        )

    await ctx.trigger_service.delete_trigger(user_id=ctx.user.id, trigger_id=t1.id)
    remaining = await ctx.trigger_service.list_triggers_for_card(
        user_id=ctx.user.id,
        card_id=checklist_card.id,
    )
    assert [t.id for t in remaining] == [t2.id]
