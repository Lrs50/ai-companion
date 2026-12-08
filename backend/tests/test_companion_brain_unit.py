import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.companions import FileCompanionCatalog
from ai_companion.adapters.db.base import Base, create_engine_and_sessionmaker
from ai_companion.adapters.db.repositories import (
    SqlActionRepository,
    SqlAuthRepository,
    SqlChatRepository,
    SqlDashboardRepository,
    SqlMemoryRepository,
    SqlPreferencesRepository,
    SqlTriggerRepository,
)
from ai_companion.adapters.events import UserEventBroker
from ai_companion.domain.actions import to_public_action
from ai_companion.domain.agent import (
    AgentEvent,
    AgentTurnRequest,
    ToolExecutor,
    ToolSchema,
    WebSearchResult,
)
from ai_companion.domain.auth import User
from ai_companion.domain.chat import CreateThreadRequest, SendChatRequest
from ai_companion.domain.companion import (
    build_companion_system_prompt,
    choose_thinking_level,
    should_suggest_full_chat,
)
from ai_companion.domain.dashboard import CardConfig, ChecklistItem, DashboardCard
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.memory import UserMemory
from ai_companion.domain.preferences import UpdatePreferencesRequest
from ai_companion.domain.triggers import (
    CardTrigger,
    CreateTriggerRequest,
    TriggerSchedule,
    UpdateTriggerRequest,
    is_trigger_due,
    validate_trigger_schedule,
)
from ai_companion.services.actions import CompanionActionService
from ai_companion.services.chat import ChatService
from ai_companion.services.preferences import PreferencesService
from ai_companion.services.tools import CompanionToolExecutor, get_core_tool_schemas
from ai_companion.services.triggers import TriggerService

REPO_COMPANION_DIR = Path(__file__).resolve().parents[2] / "companion"
BASE_NOW = datetime(2026, 6, 15, 14, 30, tzinfo=UTC)


@dataclass
class UnitContext:
    session: AsyncSession
    user: User
    other_user: User
    auth_repo: SqlAuthRepository
    dashboard_repo: SqlDashboardRepository
    memory_repo: SqlMemoryRepository
    chat_repo: SqlChatRepository
    action_repo: SqlActionRepository
    trigger_repo: SqlTriggerRepository
    preferences_repo: SqlPreferencesRepository
    catalog: FileCompanionCatalog
    trigger_service: TriggerService
    preferences_service: PreferencesService
    action_service: CompanionActionService


@pytest.fixture
async def ctx(tmp_path: Path) -> AsyncIterator[UnitContext]:
    db_file = (tmp_path / "companion_brain_unit.db").as_posix()
    engine, session_factory = create_engine_and_sessionmaker(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        auth_repo = SqlAuthRepository(session)
        dashboard_repo = SqlDashboardRepository(session)
        memory_repo = SqlMemoryRepository(session)
        chat_repo = SqlChatRepository(session)
        action_repo = SqlActionRepository(session)
        trigger_repo = SqlTriggerRepository(session)
        preferences_repo = SqlPreferencesRepository(session)
        catalog = FileCompanionCatalog(REPO_COMPANION_DIR)

        user = await auth_repo.create_user(
            user_id=str(uuid.uuid4()),
            email="alice@example.com",
            display_name="Alice",
            password_hash="hashed-secret",
            created_at=BASE_NOW,
        )
        other_user = await auth_repo.create_user(
            user_id=str(uuid.uuid4()),
            email="bob@example.com",
            display_name="Bob",
            password_hash="hashed-secret",
            created_at=BASE_NOW,
        )

        trigger_service = TriggerService(trigger_repo=trigger_repo, dashboard_repo=dashboard_repo)
        preferences_service = PreferencesService(repo=preferences_repo, companion_catalog=catalog)
        action_service = CompanionActionService(
            action_repo=action_repo,
            dashboard_repo=dashboard_repo,
            memory_repo=memory_repo,
            trigger_repo=trigger_repo,
        )

        yield UnitContext(
            session=session,
            user=user,
            other_user=other_user,
            auth_repo=auth_repo,
            dashboard_repo=dashboard_repo,
            memory_repo=memory_repo,
            chat_repo=chat_repo,
            action_repo=action_repo,
            trigger_repo=trigger_repo,
            preferences_repo=preferences_repo,
            catalog=catalog,
            trigger_service=trigger_service,
            preferences_service=preferences_service,
            action_service=action_service,
        )

    await engine.dispose()


class FakeWebSearcher:
    def __init__(self, answer: str = "Sunny, 22C", sources: list[str] | None = None) -> None:
        self._answer = answer
        self._sources = sources if sources is not None else ["https://example.com/weather"]
        self.queries: list[str] = []

    async def search(self, *, query: str) -> WebSearchResult:
        self.queries.append(query)
        return WebSearchResult(answer=self._answer, sources=self._sources)


class FakeAgentRunner:
    def __init__(self, *, checklist_card_id: str, delete_space_id: str) -> None:
        self._checklist_card_id = checklist_card_id
        self._delete_space_id = delete_space_id
        self.requests: list[AgentTurnRequest] = []
        self.tool_results: list[tuple[str, bool, str]] = []
        self.prewarm_calls: list[tuple[str, str, list[ToolSchema]]] = []
        self.aborted_users: list[str] = []
        self.shutdown_called = False

    async def stream_turn(
        self,
        request: AgentTurnRequest,
        tool_executor: ToolExecutor,
    ) -> AsyncIterator[AgentEvent]:
        self.requests.append(request)

        if request.thinking_level != "off":
            yield AgentEvent(type="thinking_start")
            yield AgentEvent(type="thinking_end")

        yield AgentEvent(
            type="tool_start",
            tool_name="add_checklist_item",
            tool_label="Updating checklist",
        )
        add_res = await tool_executor.execute_tool(
            tool_name="add_checklist_item",
            arguments={"card_id": self._checklist_card_id, "text": "Buy oat milk"},
        )
        self.tool_results.append(("add_checklist_item", add_res.ok, add_res.summary))
        yield AgentEvent(
            type="tool_end",
            tool_name="add_checklist_item",
            tool_label="Updating checklist",
        )

        yield AgentEvent(
            type="tool_start",
            tool_name="delete_space",
            tool_label="Proposing workspace removal",
        )
        del_res = await tool_executor.execute_tool(
            tool_name="delete_space",
            arguments={"space_id": self._delete_space_id},
        )
        self.tool_results.append(("delete_space", del_res.ok, del_res.summary))
        yield AgentEvent(
            type="tool_end",
            tool_name="delete_space",
            tool_label="Proposing workspace removal",
        )

        yield AgentEvent(
            type="tool_start",
            tool_name="set_companion_mood",
            tool_label="Setting mood",
        )
        mood_res = await tool_executor.execute_tool(
            tool_name="set_companion_mood",
            arguments={"mood": "happy", "perch": "desk_corner"},
        )
        self.tool_results.append(("set_companion_mood", mood_res.ok, mood_res.summary))
        yield AgentEvent(
            type="tool_end",
            tool_name="set_companion_mood",
            tool_label="Setting mood",
        )

        yield AgentEvent(type="token", text="Added oat milk to your list ")
        yield AgentEvent(type="token", text="and staged the workspace deletion for confirmation.")

    async def prewarm(
        self,
        *,
        user_id: str,
        model: str,
        tools: list[ToolSchema],
    ) -> None:
        self.prewarm_calls.append((user_id, model, tools))

    async def abort_turn(self, *, user_id: str) -> bool:
        self.aborted_users.append(user_id)
        return True

    async def shutdown(self) -> None:
        self.shutdown_called = True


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

    assert len(with_web) == 20
    assert len(without_web) == 19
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


async def test_preferences_service_and_user_event_broker(ctx: UnitContext) -> None:
    defaults = await ctx.preferences_service.get_preferences(
        user_id=ctx.user.id,
        now=BASE_NOW,
    )
    assert defaults.active_companion_id == "nebi"
    assert defaults.quiet_hours_start == "23:00"
    assert defaults.quiet_hours_end == "07:00"

    updated = await ctx.preferences_service.update_preferences(
        user_id=ctx.user.id,
        payload=UpdatePreferencesRequest(
            active_companion_id="nebi",
            quiet_hours_start="22:30",
            quiet_hours_end="06:45",
            chat_model="gemini-2.5-pro",
        ),
        now=BASE_NOW + timedelta(minutes=1),
    )
    assert updated.quiet_hours_start == "22:30"
    assert updated.quiet_hours_end == "06:45"
    assert updated.chat_model == "gemini-2.5-pro"

    with pytest.raises(ValidationError):
        await ctx.preferences_service.update_preferences(
            user_id=ctx.user.id,
            payload=UpdatePreferencesRequest(active_companion_id="nonexistent_cat"),
            now=BASE_NOW,
        )
    with pytest.raises(ValidationError):
        await ctx.preferences_service.update_preferences(
            user_id=ctx.user.id,
            payload=UpdatePreferencesRequest(quiet_hours_start="25:99"),
            now=BASE_NOW,
        )

    broker = UserEventBroker(max_queue_size=2)
    received_alice: list[tuple[str, dict[str, object]]] = []
    received_bob: list[tuple[str, dict[str, object]]] = []

    async def consume(
        user_id: str,
        sink: list[tuple[str, dict[str, object]]],
        expected: int,
    ) -> None:
        async for ev in broker.subscribe(user_id):
            sink.append((ev.event, ev.data))
            if len(sink) >= expected:
                break

    alice_task = asyncio.create_task(consume(ctx.user.id, received_alice, 2))
    bob_task = asyncio.create_task(consume(ctx.other_user.id, received_bob, 1))
    await asyncio.sleep(0)

    # Overflow Alice's max_queue_size=2 with 3 rapid events before she yields
    await broker.publish(ctx.user.id, "dashboard_changed", {"seq": 1})
    await broker.publish(ctx.user.id, "dashboard_changed", {"seq": 2})
    await broker.publish(ctx.user.id, "companion_signal", {"mood": "happy", "seq": 3})
    await broker.publish(ctx.other_user.id, "dashboard_changed", {"owner": "bob"})

    await asyncio.wait_for(asyncio.gather(alice_task, bob_task), timeout=2.0)
    assert [data["seq"] for _, data in received_alice] == [2, 3]
    assert received_bob == [("dashboard_changed", {"owner": "bob"})]


async def test_tool_executor_read_tools_and_web_search(ctx: UnitContext) -> None:
    thread = await ctx.chat_repo.get_or_create_quick_chat_thread(
        user_id=ctx.user.id,
        now=BASE_NOW,
    )
    space = await ctx.dashboard_repo.create_space(
        space_id=str(uuid.uuid4()),
        user_id=ctx.user.id,
        name="Home",
        position=0,
        created_at=BASE_NOW,
    )
    card = await ctx.dashboard_repo.create_card(
        DashboardCard(
            id=str(uuid.uuid4()),
            user_id=ctx.user.id,
            space_id=space.id,
            widget_id="core.note",
            x=0,
            y=0,
            w=4,
            h=3,
            config=CardConfig(title="Note", content="Hello"),
            created_at=BASE_NOW,
            updated_at=BASE_NOW,
        )
    )
    await ctx.memory_repo.upsert_memory(
        user_id=ctx.user.id,
        category="profile",
        content_md="Loves rainy nights",
        updated_at=BASE_NOW,
    )
    await ctx.trigger_service.create_trigger(
        user_id=ctx.user.id,
        card_id=card.id,
        payload=CreateTriggerRequest(
            label="Check note",
            trigger_kind="time_of_day",
            schedule=TriggerSchedule(time_hhmm="10:00"),
        ),
        now=BASE_NOW,
    )

    searcher = FakeWebSearcher()
    executor = CompanionToolExecutor(
        user_id=ctx.user.id,
        thread_id=thread.id,
        now=BASE_NOW,
        dashboard_repo=ctx.dashboard_repo,
        memory_repo=ctx.memory_repo,
        trigger_repo=ctx.trigger_repo,
        action_service=ctx.action_service,
        web_searcher=searcher,
        web_search_enabled=True,
    )

    spaces_res = await executor.execute_tool(tool_name="list_spaces", arguments={})
    cards_res = await executor.execute_tool(tool_name="list_cards", arguments={})
    mem_res = await executor.execute_tool(tool_name="list_memories", arguments={})
    trig_res = await executor.execute_tool(
        tool_name="list_triggers", arguments={"card_id": card.id}
    )
    web_res = await executor.execute_tool(tool_name="web_search", arguments={"query": "weather"})
    bad_mood = await executor.execute_tool(
        tool_name="set_companion_mood",
        arguments={"mood": "furious"},
    )
    unknown_tool = await executor.execute_tool(tool_name="launch_rockets", arguments={})

    assert spaces_res.ok is True
    assert cards_res.ok is True
    assert mem_res.ok is True
    assert trig_res.ok is True
    assert web_res.ok is True and web_res.summary == "Sunny, 22C"
    assert searcher.queries == ["weather"]
    assert bad_mood.ok is False
    assert unknown_tool.ok is False
    assert executor.dashboard_mutated is False

    disabled_executor = CompanionToolExecutor(
        user_id=ctx.user.id,
        thread_id=thread.id,
        now=BASE_NOW,
        dashboard_repo=ctx.dashboard_repo,
        memory_repo=ctx.memory_repo,
        trigger_repo=ctx.trigger_repo,
        action_service=ctx.action_service,
        web_searcher=searcher,
        web_search_enabled=False,
    )
    disabled_web = await disabled_executor.execute_tool(
        tool_name="web_search",
        arguments={"query": "weather"},
    )
    assert disabled_web.ok is False


async def test_chat_service_streaming_turn_and_quick_chat_deletion_guard(ctx: UnitContext) -> None:
    home_space = await ctx.dashboard_repo.create_space(
        space_id=str(uuid.uuid4()),
        user_id=ctx.user.id,
        name="Home",
        position=0,
        created_at=BASE_NOW,
    )
    old_space = await ctx.dashboard_repo.create_space(
        space_id=str(uuid.uuid4()),
        user_id=ctx.user.id,
        name="Archive",
        position=1,
        created_at=BASE_NOW,
    )
    groceries_card = await ctx.dashboard_repo.create_card(
        DashboardCard(
            id=str(uuid.uuid4()),
            user_id=ctx.user.id,
            space_id=home_space.id,
            widget_id="core.checklist",
            x=0,
            y=0,
            w=4,
            h=4,
            config=CardConfig(
                title="Groceries",
                items=[ChecklistItem(id="g1", text="Coffee beans", done=False)],
            ),
            created_at=BASE_NOW,
            updated_at=BASE_NOW,
        )
    )
    await ctx.memory_repo.upsert_memory(
        user_id=ctx.user.id,
        category="diet",
        content_md="- Dairy-free milk",
        updated_at=BASE_NOW,
    )

    runner = FakeAgentRunner(
        checklist_card_id=groceries_card.id,
        delete_space_id=old_space.id,
    )
    chat_service = ChatService(
        ctx.chat_repo,
        dashboard_repo=ctx.dashboard_repo,
        memory_repo=ctx.memory_repo,
        trigger_repo=ctx.trigger_repo,
        action_service=ctx.action_service,
        preferences_service=ctx.preferences_service,
        companion_catalog=ctx.catalog,
        agent_runner=runner,
        default_chat_model="gemini-flash-latest",
    )

    new_thread = await chat_service.create_thread(
        user_id=ctx.user.id,
        payload=CreateThreadRequest(title="New Talk"),
        now=BASE_NOW,
    )
    assert new_thread.title == "New Talk"

    events = [
        event
        async for event in chat_service.stream_turn(
            user=ctx.user,
            thread_id=new_thread.id,
            payload=SendChatRequest(
                content="Add oat milk to groceries and remove the Archive workspace",
                surface="chat_page",
                web_search=True,
            ),
            now=BASE_NOW + timedelta(seconds=5),
        )
    ]

    event_types = [ev.type for ev in events]
    assert "thinking_start" in event_types
    assert "thinking_end" in event_types
    assert "tool_start" in event_types
    assert "tool_end" in event_types
    assert "companion_signal" in event_types
    assert "token" in event_types
    assert event_types[-1] == "done"

    signal_events = [ev for ev in events if ev.type == "companion_signal"]
    assert len(signal_events) == 1
    assert signal_events[0].mood == "happy"
    assert signal_events[0].perch == "desk_corner"

    token_text = "".join(ev.text for ev in events if ev.type == "token")
    assert (
        token_text
        == "Added oat milk to your list and staged the workspace deletion for confirmation."
    )

    done_event = events[-1]
    assert done_event.dashboard_mutated is True
    assert done_event.turn is not None
    assert done_event.turn.thread_id == new_thread.id
    assert done_event.turn.suggest_full_chat is False

    assistant_msg = done_event.turn.assistant_message
    assert assistant_msg.content == token_text
    assert "Updated a checklist" in assistant_msg.tool_badges
    assert "Proposed workspace change" in assistant_msg.tool_badges

    actions = done_event.turn.actions
    assert len(actions) == 2
    assert len(assistant_msg.actions) == 2
    by_type = {action.action_type: action for action in actions}

    add_action = by_type["add_checklist_item"]
    assert add_action.status == "applied"
    assert add_action.is_destructive is False
    assert add_action.can_undo is True
    assert add_action.message_id == assistant_msg.id

    del_action = by_type["delete_space"]
    assert del_action.status == "pending"
    assert del_action.is_destructive is True
    assert del_action.can_undo is False
    assert del_action.message_id == assistant_msg.id

    # Verify checklist item applied while Archive space stays intact pending confirmation
    updated_groceries = await ctx.dashboard_repo.get_card(
        user_id=ctx.user.id,
        card_id=groceries_card.id,
    )
    assert updated_groceries is not None and updated_groceries.config.items is not None
    assert [item.text for item in updated_groceries.config.items] == [
        "Coffee beans",
        "Buy oat milk",
    ]
    assert await ctx.dashboard_repo.get_space(ctx.user.id, old_space.id) is not None

    # Verify prompt, thinking level, and tool schemas sent to FakeAgentRunner
    assert len(runner.requests) == 1
    assert runner.requests[0].thinking_level == "low"
    assert len(runner.requests[0].tools) == 20
    sent_prompt = runner.requests[0].system_prompt
    assert "Nebi" in sent_prompt
    assert "Dairy-free milk" in sent_prompt
    assert 'Workspace "Home"' in sent_prompt
    assert 'Card "Groceries"' in sent_prompt

    await chat_service.prewarm_companion(user_id=ctx.user.id, now=BASE_NOW)
    assert len(runner.prewarm_calls) == 1
    prewarm_user_id, prewarm_model, prewarm_tools = runner.prewarm_calls[0]
    assert prewarm_user_id == ctx.user.id
    assert prewarm_model == "gemini-flash-latest"
    assert len(prewarm_tools) == 20

    assert await chat_service.abort_turn(user_id=ctx.user.id) is True
    assert runner.aborted_users == [ctx.user.id]

    # Verify "New Talk" thread was auto-titled
    refreshed_thread = await ctx.chat_repo.get_thread(
        user_id=ctx.user.id,
        thread_id=new_thread.id,
    )
    assert refreshed_thread is not None
    assert refreshed_thread.title != "New Talk"
    assert refreshed_thread.title.startswith("Add oat milk to groceries")

    # Verify reloading messages from DB includes attached actions
    persisted_messages = await chat_service.list_thread_messages(
        user_id=ctx.user.id,
        thread_id=new_thread.id,
    )
    assert len(persisted_messages) == 2
    assert len(persisted_messages[1].actions) == 2

    # Verify Quick Chat thread cannot be deleted, while regular threads can
    quick_chat = await chat_service.get_or_create_quick_chat(
        user_id=ctx.user.id,
        now=BASE_NOW,
    )
    assert quick_chat.is_default_quick_chat is True
    with pytest.raises(ValidationError):
        await chat_service.delete_thread(user_id=ctx.user.id, thread_id=quick_chat.id)

    await chat_service.delete_thread(user_id=ctx.user.id, thread_id=new_thread.id)
    assert await ctx.chat_repo.get_thread(user_id=ctx.user.id, thread_id=new_thread.id) is None
