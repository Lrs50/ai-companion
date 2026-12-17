import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ai_companion.adapters.companions import FileCompanionCatalog
from ai_companion.adapters.crypto import resolve_fernet_cipher
from ai_companion.adapters.db.base import Base, create_engine_and_sessionmaker
from ai_companion.adapters.db.models import UserRow
from ai_companion.adapters.db.repositories import (
    SqlActionRepository,
    SqlChatRepository,
    SqlDashboardRepository,
    SqlExtensionRepository,
    SqlMemoryRepository,
    SqlPreferencesRepository,
    SqlTriggerRepository,
)
from ai_companion.adapters.events import UserEventBroker
from ai_companion.adapters.extensions import (
    FileExtensionRegistry,
    HostExtensionContextFactory,
    OAuthManager,
)
from ai_companion.adapters.settings import REPO_ROOT
from ai_companion.domain.agent import AgentEvent, AgentTurnRequest, ToolExecutor, ToolSchema
from ai_companion.domain.auth import User
from ai_companion.domain.chat import CreateThreadRequest, SendChatRequest
from ai_companion.domain.dashboard import CardConfig, ChecklistItem, DashboardCard
from ai_companion.domain.errors import ValidationError
from ai_companion.domain.extensions import UpdateExtensionConfigRequest
from ai_companion.domain.preferences import UpdatePreferencesRequest
from ai_companion.domain.triggers import (
    CreateTriggerRequest,
    TriggerSchedule,
)
from ai_companion.services.actions import CompanionActionService
from ai_companion.services.chat import ChatService
from ai_companion.services.extensions import ExtensionService
from ai_companion.services.preferences import PreferencesService
from ai_companion.services.tools import CompanionToolExecutor
from tests.companion_brain_fixtures import FakeAgentRunner, FakeWebSearcher, UnitContext

pytest_plugins = ["tests.companion_brain_fixtures"]

BASE_NOW = datetime(2026, 6, 15, 14, 30, tzinfo=UTC)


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


@pytest.mark.asyncio
async def test_reset_quick_chat_archives_previous_and_promotes_fresh(ctx: UnitContext) -> None:
    chat_service = ChatService(
        repo=ctx.chat_repo,
        dashboard_repo=ctx.dashboard_repo,
        memory_repo=ctx.memory_repo,
        trigger_repo=ctx.trigger_repo,
        action_service=ctx.action_service,
        preferences_service=ctx.preferences_service,
        companion_catalog=ctx.catalog,
        agent_runner=None,
        web_searcher=FakeWebSearcher(),
        default_chat_model="gemini-flash-latest",
    )

    initial = await chat_service.get_or_create_quick_chat(user_id=ctx.user.id, now=BASE_NOW)
    # Empty quick chat reset is a safe no-op
    same = await chat_service.reset_quick_chat(user_id=ctx.user.id, now=BASE_NOW)
    assert same.id == initial.id

    # Send a message in quick chat, then reset
    await chat_service.send_message(
        user=ctx.user,
        payload=SendChatRequest(content="Plan my evening workout and dinner"),
        now=BASE_NOW,
        thread_id=initial.id,
    )
    later = BASE_NOW + timedelta(minutes=5)
    fresh = await chat_service.reset_quick_chat(user_id=ctx.user.id, now=later)

    assert fresh.id != initial.id
    assert fresh.is_default_quick_chat is True
    assert fresh.title == "Quick Chat"
    assert await chat_service.list_thread_messages(user_id=ctx.user.id, thread_id=fresh.id) == []

    archived = await ctx.chat_repo.get_thread(user_id=ctx.user.id, thread_id=initial.id)
    assert archived is not None
    assert archived.is_default_quick_chat is False
    assert archived.title.startswith("Plan my evening workout")
    archived_msgs = await chat_service.list_thread_messages(
        user_id=ctx.user.id,
        thread_id=initial.id,
    )
    assert len(archived_msgs) == 2


@pytest.mark.asyncio
async def test_stream_turn_does_not_deadlock_sqlite_with_extension_and_card_writes(
    tmp_path: Path,
) -> None:
    db_file = (tmp_path / "no_deadlock.db").as_posix()
    engine, session_factory = create_engine_and_sessionmaker(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    user_id = "u-lock-test"
    user = User(
        id=user_id,
        email="lock@example.com",
        display_name="Lock Tester",
        created_at=BASE_NOW,
    )
    async with session_factory() as setup_session:
        setup_session.add(
            UserRow(
                id=user_id,
                email=user.email,
                display_name=user.display_name,
                password_hash="hash",
                created_at=BASE_NOW,
            )
        )
        await setup_session.flush()
        dash_setup = SqlDashboardRepository(setup_session)
        space = await dash_setup.create_space(
            space_id="sp-1",
            user_id=user_id,
            name="Home",
            position=0,
            created_at=BASE_NOW,
        )
        card = await dash_setup.create_card(
            DashboardCard(
                id="card-del",
                user_id=user_id,
                space_id=space.id,
                widget_id="core.note",
                x=0,
                y=0,
                w=4,
                h=3,
                config=CardConfig(title="Today"),
                created_at=BASE_NOW,
                updated_at=BASE_NOW,
            )
        )
        await setup_session.commit()

    registry = FileExtensionRegistry(REPO_ROOT / "extensions")
    ext_repo = SqlExtensionRepository(session_factory)
    cipher = resolve_fernet_cipher("", tmp_path / ".key")
    oauth = OAuthManager(credentials_resolver=lambda _p: None)
    ext_service = ExtensionService(
        registry=registry,
        repo=ext_repo,
        cipher=cipher,
        oauth=oauth,
        context_factory=HostExtensionContextFactory(
            repo=ext_repo,
            cipher=cipher,
            oauth_manager=oauth,
        ),
    )
    await ext_service.update_config(
        user_id=user_id,
        extension_id="google_tasks",
        payload=UpdateExtensionConfigRequest(enabled=True),
        now=BASE_NOW,
    )

    class _ConcurrentWriteRunner:
        async def stream_turn(
            self,
            request: AgentTurnRequest,
            tool_executor: ToolExecutor,
        ) -> AsyncIterator[AgentEvent]:
            _ = request
            mem_res = await tool_executor.execute_tool(
                tool_name="upsert_memory",
                arguments={"category": "preferences", "content_md": "- Use Google Tasks"},
            )
            assert mem_res.ok is True

            # Concurrent external session deleting a card while chat turn is mid-flight
            async with session_factory() as card_session:
                card_repo = SqlDashboardRepository(card_session)
                deleted = await card_repo.delete_card(user_id=user_id, card_id=card.id)
                await card_session.commit()
                assert deleted is True

            # Extension tool writing on its own separate SQLite session
            task_res = await tool_executor.execute_tool(
                tool_name="ext_google_tasks_create_task",
                arguments={"title": "Gym with girlfriend"},
            )
            assert task_res.ok is True
            yield AgentEvent(type="token", text="Done without lock!")
            yield AgentEvent(type="done", text="Done without lock!")

        async def prewarm(
            self,
            *,
            user_id: str,
            model: str,
            tools: list[ToolSchema],
        ) -> None:
            _ = (user_id, model, tools)

        async def abort_turn(self, *, user_id: str) -> bool:
            _ = user_id
            return False

        async def shutdown(self) -> None:
            return None

    async with session_factory() as chat_session:
        dash_repo = SqlDashboardRepository(chat_session)
        mem_repo = SqlMemoryRepository(chat_session)
        trig_repo = SqlTriggerRepository(chat_session)
        chat_service = ChatService(
            repo=SqlChatRepository(chat_session),
            dashboard_repo=dash_repo,
            memory_repo=mem_repo,
            trigger_repo=trig_repo,
            action_service=CompanionActionService(
                action_repo=SqlActionRepository(chat_session),
                dashboard_repo=dash_repo,
                memory_repo=mem_repo,
                trigger_repo=trig_repo,
            ),
            preferences_service=PreferencesService(
                repo=SqlPreferencesRepository(chat_session),
                companion_catalog=FileCompanionCatalog(REPO_ROOT / "companion"),
            ),
            agent_runner=_ConcurrentWriteRunner(),
            extension_service=ext_service,
            commit_fn=chat_session.commit,
        )
        events = [
            ev
            async for ev in chat_service.stream_turn(
                user=user,
                thread_id=None,
                payload=SendChatRequest(content="Use google tasks"),
                now=BASE_NOW,
            )
        ]
        await chat_session.commit()

    assert any(ev.type == "done" for ev in events)
    await engine.dispose()
