from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ai_companion.adapters.db import models as _models
from ai_companion.adapters.db.base import Base, create_engine_and_sessionmaker
from ai_companion.adapters.security import Argon2PasswordHasher
from ai_companion.adapters.settings import Settings
from ai_companion.domain.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from ai_companion.domain.health import HealthStatus
from ai_companion.entrypoints.deps import RuntimeDeps, get_runtime_deps
from ai_companion.entrypoints.routes import auth as auth_routes
from ai_companion.entrypoints.routes import chat as chat_routes
from ai_companion.entrypoints.routes import dashboard as dashboard_routes
from ai_companion.entrypoints.routes import memory as memory_routes
from ai_companion.services.health import get_health

_ = _models


def _status_for_domain_error(exc: DomainError) -> int:
    if isinstance(exc, ConflictError):
        return status.HTTP_409_CONFLICT
    if isinstance(exc, UnauthorizedError):
        return status.HTTP_401_UNAUTHORIZED
    if isinstance(exc, NotFoundError):
        return status.HTTP_404_NOT_FOUND
    if isinstance(exc, ValidationError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT
    return status.HTTP_400_BAD_REQUEST


def create_app(
    settings: Settings | None = None,
    *,
    auto_create_tables: bool = True,
) -> FastAPI:
    resolved_settings = settings or Settings()
    engine, session_factory = create_engine_and_sessionmaker(resolved_settings.database_url)
    runtime_deps = RuntimeDeps(
        settings=resolved_settings,
        session_factory=session_factory,
        hasher=Argon2PasswordHasher(),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if auto_create_tables:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        yield
        await engine.dispose()

    application = FastAPI(
        title="AI Companion",
        version=resolved_settings.app_version,
        lifespan=lifespan,
    )
    application.dependency_overrides[get_runtime_deps] = lambda: runtime_deps

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(DomainError)
    async def _handle_domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=_status_for_domain_error(exc),
            content={"detail": exc.message},
        )

    @application.get("/api/health", response_model=HealthStatus)
    async def health() -> HealthStatus:
        return get_health(
            version=resolved_settings.app_version,
            database_dialect=resolved_settings.database_dialect,
        )

    application.include_router(auth_routes.router)
    application.include_router(dashboard_routes.router)
    application.include_router(memory_routes.router)
    application.include_router(chat_routes.router)

    return application


app = create_app()
