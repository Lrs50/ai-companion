from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_companion.adapters.companions import FileCompanionCatalog
from ai_companion.adapters.db.repositories import (
    SqlActionRepository,
    SqlAuthRepository,
    SqlChatRepository,
    SqlCompanionEventRepository,
    SqlDashboardRepository,
    SqlMemoryRepository,
    SqlPreferencesRepository,
    SqlTriggerRepository,
)
from ai_companion.adapters.events import UserEventBroker
from ai_companion.adapters.security import (
    Argon2PasswordHasher,
    generate_session_token,
    hash_session_token,
)
from ai_companion.adapters.settings import Settings
from ai_companion.domain.agent import AgentRunner, WebSearcher
from ai_companion.domain.auth import User
from ai_companion.services.actions import CompanionActionService
from ai_companion.services.auth import AuthService
from ai_companion.services.chat import ChatService
from ai_companion.services.dashboard import DashboardService
from ai_companion.services.heartbeat import HeartbeatService
from ai_companion.services.memory import MemoryService
from ai_companion.services.preferences import PreferencesService
from ai_companion.services.triggers import TriggerService


@dataclass(frozen=True)
class RuntimeDeps:
    settings: Settings
    session_factory: async_sessionmaker[AsyncSession]
    hasher: Argon2PasswordHasher
    companion_catalog: FileCompanionCatalog
    agent_runner: AgentRunner | None
    web_searcher: WebSearcher
    event_broker: UserEventBroker


def get_runtime_deps() -> RuntimeDeps:
    raise RuntimeError("RuntimeDeps was not configured on the FastAPI application.")


async def get_db_session(
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
) -> AsyncIterator[AsyncSession]:
    async with deps.session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_companion_catalog(
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
) -> FileCompanionCatalog:
    return deps.companion_catalog


def get_event_broker(
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
) -> UserEventBroker:
    return deps.event_broker


def build_chat_service(deps: RuntimeDeps, session: AsyncSession) -> ChatService:
    dashboard_repo = SqlDashboardRepository(session)
    memory_repo = SqlMemoryRepository(session)
    trigger_repo = SqlTriggerRepository(session)
    action_service = CompanionActionService(
        action_repo=SqlActionRepository(session),
        dashboard_repo=dashboard_repo,
        memory_repo=memory_repo,
        trigger_repo=trigger_repo,
    )
    preferences_service = PreferencesService(
        repo=SqlPreferencesRepository(session),
        companion_catalog=deps.companion_catalog,
    )
    return ChatService(
        repo=SqlChatRepository(session),
        dashboard_repo=dashboard_repo,
        memory_repo=memory_repo,
        trigger_repo=trigger_repo,
        action_service=action_service,
        preferences_service=preferences_service,
        companion_catalog=deps.companion_catalog,
        agent_runner=deps.agent_runner,
        web_searcher=deps.web_searcher,
        default_chat_model=deps.settings.default_chat_model,
    )


def get_auth_service(
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthService:
    return AuthService(
        auth_repo=SqlAuthRepository(session),
        dashboard_repo=SqlDashboardRepository(session),
        memory_repo=SqlMemoryRepository(session),
        hasher=deps.hasher,
        token_generator=generate_session_token,
        token_hasher=hash_session_token,
        session_ttl_days=deps.settings.session_ttl_days,
    )


def get_dashboard_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> DashboardService:
    return DashboardService(repo=SqlDashboardRepository(session))


def get_memory_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> MemoryService:
    return MemoryService(repo=SqlMemoryRepository(session))


def get_preferences_service(
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PreferencesService:
    return PreferencesService(
        repo=SqlPreferencesRepository(session),
        companion_catalog=deps.companion_catalog,
    )


def get_trigger_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TriggerService:
    return TriggerService(
        trigger_repo=SqlTriggerRepository(session),
        dashboard_repo=SqlDashboardRepository(session),
    )


def get_action_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CompanionActionService:
    return CompanionActionService(
        action_repo=SqlActionRepository(session),
        dashboard_repo=SqlDashboardRepository(session),
        memory_repo=SqlMemoryRepository(session),
        trigger_repo=SqlTriggerRepository(session),
    )


def build_heartbeat_service(deps: RuntimeDeps, session: AsyncSession) -> HeartbeatService:
    preferences_service = PreferencesService(
        repo=SqlPreferencesRepository(session),
        companion_catalog=deps.companion_catalog,
    )
    return HeartbeatService(
        auth_repo=SqlAuthRepository(session),
        dashboard_repo=SqlDashboardRepository(session),
        memory_repo=SqlMemoryRepository(session),
        trigger_repo=SqlTriggerRepository(session),
        event_repo=SqlCompanionEventRepository(session),
        preferences_service=preferences_service,
        companion_catalog=deps.companion_catalog,
        event_publisher=deps.event_broker,
        agent_runner=deps.agent_runner,
        default_heartbeat_model=deps.settings.default_heartbeat_model,
    )


def get_chat_service(
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ChatService:
    return build_chat_service(deps, session)


def get_heartbeat_service(
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> HeartbeatService:
    return build_heartbeat_service(deps, session)


async def get_current_user(
    request: Request,
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    token = request.cookies.get(deps.settings.session_cookie_name)
    return await auth_service.authenticate(token, now=datetime.now(UTC))
