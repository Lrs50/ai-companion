from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_companion.adapters.db.repositories import (
    SqlAuthRepository,
    SqlChatRepository,
    SqlDashboardRepository,
    SqlMemoryRepository,
)
from ai_companion.adapters.security import (
    Argon2PasswordHasher,
    generate_session_token,
    hash_session_token,
)
from ai_companion.adapters.settings import Settings
from ai_companion.domain.auth import User
from ai_companion.services.auth import AuthService
from ai_companion.services.chat import ChatService
from ai_companion.services.dashboard import DashboardService
from ai_companion.services.memory import MemoryService


@dataclass(frozen=True)
class RuntimeDeps:
    settings: Settings
    session_factory: async_sessionmaker[AsyncSession]
    hasher: Argon2PasswordHasher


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


def get_chat_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ChatService:
    return ChatService(repo=SqlChatRepository(session))


async def get_current_user(
    request: Request,
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    token = request.cookies.get(deps.settings.session_cookie_name)
    return await auth_service.authenticate(token, now=datetime.now(UTC))
