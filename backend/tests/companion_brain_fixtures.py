import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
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
from ai_companion.domain.agent import (
    AgentEvent,
    AgentTurnRequest,
    ToolExecutor,
    ToolSchema,
    WebSearchResult,
)
from ai_companion.domain.auth import User
from ai_companion.services.actions import CompanionActionService
from ai_companion.services.preferences import PreferencesService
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
