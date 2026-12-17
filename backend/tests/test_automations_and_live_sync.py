import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from ai_companion.adapters.companions import FileCompanionCatalog
from ai_companion.adapters.crypto import resolve_fernet_cipher
from ai_companion.adapters.db.base import Base, create_engine_and_sessionmaker
from ai_companion.adapters.db.repositories import (
    SqlAuthRepository,
    SqlAutomationRepository,
    SqlCompanionEventRepository,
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
from ai_companion.domain.agent import AgentEvent, AgentTurnRequest, ToolExecutor, ToolSchema
from ai_companion.domain.companion import build_companion_system_prompt
from ai_companion.domain.extensions import UpdateExtensionConfigRequest
from ai_companion.domain.sdk import ExtensionEvent, WorldStateSlice
from ai_companion.services.automations import AutomationService
from ai_companion.services.extensions import ExtensionService
from ai_companion.services.heartbeat import HeartbeatService
from ai_companion.services.preferences import PreferencesService

REPO_ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS_ROOT = REPO_ROOT / "extensions"
COMPANIONS_ROOT = REPO_ROOT / "companion"


class _FakeAutomationRunner:
    def __init__(self, *, tool_to_call: str | None = None) -> None:
        self.tool_to_call = tool_to_call
        self.requests: list[AgentTurnRequest] = []

    async def stream_turn(
        self,
        request: AgentTurnRequest,
        tool_executor: ToolExecutor,
    ) -> AsyncIterator[AgentEvent]:
        self.requests.append(request)
        if self.tool_to_call is not None:
            await tool_executor.execute_tool(
                tool_name=self.tool_to_call,
                arguments={"title": "Logged task", "list_id": "@default"},
            )
            yield AgentEvent(type="token", text="Logged your completed task.")
        else:
            yield AgentEvent(
                type="token",
                text=(
                    '{"action":"nudge","tier":"ambient","topic":"extension:insight",'
                    '"mood":"happy","message":"You have 2 tasks due today."}'
                ),
            )
        yield AgentEvent(type="done")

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


async def _make_session_factory(
    tmp_path: Path,
) -> tuple[async_sessionmaker[AsyncSession], AsyncEngine]:
    db_path = tmp_path / "automations.db"
    engine, session_factory = create_engine_and_sessionmaker(
        f"sqlite+aiosqlite:///{db_path.as_posix()}"
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return session_factory, engine


class _SpyDispatcher:
    def __init__(self, inner: AutomationService) -> None:
        self._inner = inner
        self.events: list[ExtensionEvent] = []

    async def dispatch_event(self, *, user_id: str, event: ExtensionEvent) -> int:
        self.events.append(event)
        return await self._inner.dispatch_event(user_id=user_id, event=event)


@pytest.mark.asyncio
async def test_extension_updated_sse_and_task_completed_automation(tmp_path: Path) -> None:
    session_factory, engine = await _make_session_factory(tmp_path)
    try:
        now = datetime(2026, 12, 17, 15, 0, tzinfo=UTC)
        async with session_factory() as session:
            user = await SqlAuthRepository(session).create_user(
                user_id="user-auto-1",
                email="auto@example.com",
                display_name="Lucas",
                password_hash="hashed",
                created_at=now,
            )
            await session.commit()

        registry = FileExtensionRegistry(EXTENSIONS_ROOT)
        registry.reload()
        ext_repo = SqlExtensionRepository(session_factory)
        cipher = resolve_fernet_cipher("", tmp_path / "secret.key")
        oauth = OAuthManager(credentials_resolver=lambda _: None)
        broker = UserEventBroker()
        ctx_factory = HostExtensionContextFactory(
            repo=ext_repo,
            cipher=cipher,
            oauth_manager=oauth,
        )
        ext_service = ExtensionService(
            registry=registry,
            repo=ext_repo,
            cipher=cipher,
            oauth=oauth,
            context_factory=ctx_factory,
            event_publisher=broker,
        )
        runner = _FakeAutomationRunner(tool_to_call="ext_google_tasks_add_task")
        auto_repo = SqlAutomationRepository(session_factory)
        catalog = FileCompanionCatalog(COMPANIONS_ROOT)
        auto_service = AutomationService(
            repo=auto_repo,
            extension_service=ext_service,
            agent_runner=runner,
            default_model="gemini-flash-latest",
            companion_catalog=catalog,
            event_publisher=broker,
        )
        spy_dispatcher = _SpyDispatcher(auto_service)
        ext_service.set_automation_dispatcher(spy_dispatcher)

        await ext_service.update_config(
            user_id=user.id,
            extension_id="google_tasks",
            payload=UpdateExtensionConfigRequest(enabled=True),
            now=now,
        )
        active_events = await ext_service.list_active_events_for_user(user_id=user.id)
        assert ("google_tasks", ["task_completed", "task_created"]) in active_events
        companion = catalog.get_companion("nebi")
        assert companion is not None
        prompt_with_events = build_companion_system_prompt(
            companion=companion,
            display_name=user.display_name,
            memories=[],
            spaces_summary="",
            now=now,
            surface="chat_page",
            web_search_enabled=False,
            extension_events=active_events,
        )
        assert "## Automation Events" in prompt_with_events
        assert "- google_tasks: task_completed, task_created" in prompt_with_events

        # Create a rule for google_tasks.task_completed
        rule = await auto_service.create_rule(
            user_id=user.id,
            name="Log completed tasks",
            event_source="google_tasks",
            event_type="task_completed",
            instruction="Log the completed task immediately.",
            now=now,
        )
        assert rule.event_source == "google_tasks"
        assert rule.event_type == "task_completed"

        # Capture SSE events from UserEventBroker (start subscriber before action)
        received: list[tuple[str, dict[str, object]]] = []
        sub_ready = asyncio.Event()

        async def _consume() -> None:
            sub = broker.subscribe(user.id)
            sub_ready.set()
            async for live_event in sub:
                received.append((live_event.event, live_event.data))

        sub_task = asyncio.create_task(_consume())
        await sub_ready.wait()
        await asyncio.sleep(0)

        try:
            # Create a local task via widget action
            created = await ext_service.run_widget_action(
                user_id=user.id,
                extension_id="google_tasks",
                action_name="create_task",
                payload={"title": "Buy chocolate"},
                now=now,
            )
            task_id = str(created.data["id"])
            await asyncio.sleep(0)
            assert any(
                ev == "extension_updated" and data.get("extension_id") == "google_tasks"
                for ev, data in received
            )

            # Complete the task via widget action -> emits task_completed + extension_updated
            await ext_service.run_widget_action(
                user_id=user.id,
                extension_id="google_tasks",
                action_name="toggle_task",
                payload={"id": task_id, "completed": True},
                now=now,
            )
            # Wait for scheduled background automation task
            for task in list(ext_service._background_tasks):
                await task

            assert [e.event_type for e in spy_dispatcher.events] == [
                "task_created",
                "task_completed",
            ]
            completed_ev = spy_dispatcher.events[1]
            assert completed_ev.extension_id == "google_tasks"
            assert completed_ev.payload["title"] == "Buy chocolate"
            assert len(runner.requests) == 1
            assert "Buy chocolate" in runner.requests[0].user_message

            updated_rule = await auto_repo.get_rule(user_id=user.id, rule_id=rule.id)
            assert updated_rule is not None
            assert updated_rule.last_triggered_at is not None

            # Unchecking should NOT emit task_completed
            await ext_service.run_widget_action(
                user_id=user.id,
                extension_id="google_tasks",
                action_name="toggle_task",
                payload={"id": task_id, "completed": False},
                now=now,
            )
            for task in list(ext_service._background_tasks):
                await task
            assert len(spy_dispatcher.events) == 2
        finally:
            sub_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await sub_task
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_heartbeat_runs_extension_insight_without_card_triggers(tmp_path: Path) -> None:
    session_factory, engine = await _make_session_factory(tmp_path)
    try:
        now = datetime(2026, 12, 17, 15, 0, tzinfo=UTC)
        async with session_factory() as session:
            user = await SqlAuthRepository(session).create_user(
                user_id="user-hb-ext",
                email="hb-ext@example.com",
                display_name="Lucas",
                password_hash="hashed",
                created_at=now,
            )
            await session.commit()

        ext_repo = SqlExtensionRepository(session_factory)
        await ext_repo.upsert_world_state_slice(
            user_id=user.id,
            extension_id="google_tasks",
            slice_data=WorldStateSlice(
                summary="2 open tasks due today: Buy chocolate, Gym.",
                metrics={"open_count": 2},
            ),
            updated_at=now - timedelta(minutes=5),
        )

        broker = UserEventBroker()
        catalog = FileCompanionCatalog(COMPANIONS_ROOT)
        runner = _FakeAutomationRunner(tool_to_call=None)

        async with session_factory() as session:
            hb_service = HeartbeatService(
                auth_repo=SqlAuthRepository(session),
                dashboard_repo=SqlDashboardRepository(session),
                memory_repo=SqlMemoryRepository(session),
                trigger_repo=SqlTriggerRepository(session),
                event_repo=SqlCompanionEventRepository(session),
                preferences_service=PreferencesService(
                    repo=SqlPreferencesRepository(session),
                    companion_catalog=catalog,
                ),
                companion_catalog=catalog,
                event_publisher=broker,
                agent_runner=runner,
                default_heartbeat_model="gemini-flash-latest",
                extension_repo=ext_repo,
            )
            result = await hb_service.run_for_user(user_id=user.id, now=now, force=False)
            await session.commit()

        assert result.status == "nudged"
        assert result.event is not None
        assert result.event.topic == "extension:insight"

        # Immediately running again should be suppressed by cooldown
        async with session_factory() as session:
            hb_service_2 = HeartbeatService(
                auth_repo=SqlAuthRepository(session),
                dashboard_repo=SqlDashboardRepository(session),
                memory_repo=SqlMemoryRepository(session),
                trigger_repo=SqlTriggerRepository(session),
                event_repo=SqlCompanionEventRepository(session),
                preferences_service=PreferencesService(
                    repo=SqlPreferencesRepository(session),
                    companion_catalog=catalog,
                ),
                companion_catalog=catalog,
                event_publisher=broker,
                agent_runner=runner,
                default_heartbeat_model="gemini-flash-latest",
                extension_repo=ext_repo,
            )
            second = await hb_service_2.run_for_user(
                user_id=user.id,
                now=now + timedelta(minutes=5),
                force=False,
            )
        assert second.status == "suppressed"
    finally:
        await engine.dispose()
