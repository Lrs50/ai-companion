from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ai_companion.adapters.companions import FileCompanionCatalog
from ai_companion.adapters.crypto import resolve_fernet_cipher
from ai_companion.adapters.db import models as _models
from ai_companion.adapters.db.base import Base, create_engine_and_sessionmaker
from ai_companion.adapters.events import UserEventBroker
from ai_companion.adapters.extensions import FileExtensionRegistry, OAuthManager
from ai_companion.adapters.pi import PiRpcAgentRunner
from ai_companion.adapters.security import Argon2PasswordHasher
from ai_companion.adapters.settings import Settings
from ai_companion.adapters.web_search import GeminiWebSearcher
from ai_companion.domain.agent import AgentRunner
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
from ai_companion.entrypoints.routes import companions as companions_routes
from ai_companion.entrypoints.routes import dashboard as dashboard_routes
from ai_companion.entrypoints.routes import events as events_routes
from ai_companion.entrypoints.routes import extensions as extensions_routes
from ai_companion.entrypoints.routes import heartbeat as heartbeat_routes
from ai_companion.entrypoints.routes import memory as memory_routes
from ai_companion.entrypoints.routes import preferences as preferences_routes
from ai_companion.entrypoints.routes import triggers as triggers_routes
from ai_companion.entrypoints.scheduler import HeartbeatScheduler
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
    agent_runner: AgentRunner | None = None,
    use_stub_agent: bool = False,
    enable_scheduler: bool = True,
) -> FastAPI:
    resolved_settings = settings or Settings()
    engine, session_factory = create_engine_and_sessionmaker(resolved_settings.database_url)
    companion_catalog = FileCompanionCatalog(Path(resolved_settings.companion_root_dir))
    extension_registry = FileExtensionRegistry(Path(resolved_settings.extensions_root_dir))
    secret_cipher = resolve_fernet_cipher(
        resolved_settings.encryption_key,
        Path(resolved_settings.encryption_key_file),
    )
    oauth_manager = OAuthManager(
        credentials_resolver=resolved_settings.get_oauth_client_credentials,
    )
    web_searcher = GeminiWebSearcher(
        api_key=resolved_settings.resolved_gemini_api_key,
        model=resolved_settings.default_chat_model,
    )
    event_broker = UserEventBroker()

    resolved_runner: AgentRunner | None
    if agent_runner is not None:
        resolved_runner = agent_runner
    elif not use_stub_agent and resolved_settings.resolved_gemini_api_key:
        resolved_runner = PiRpcAgentRunner(
            pi_binary=resolved_settings.pi_binary,
            gemini_api_key=resolved_settings.resolved_gemini_api_key,
            sessions_dir=Path(resolved_settings.pi_sessions_dir),
            idle_timeout_seconds=resolved_settings.pi_idle_timeout_seconds,
            turn_timeout_seconds=resolved_settings.pi_turn_timeout_seconds,
        )
    else:
        resolved_runner = None

    runtime_deps = RuntimeDeps(
        settings=resolved_settings,
        session_factory=session_factory,
        hasher=Argon2PasswordHasher(),
        companion_catalog=companion_catalog,
        extension_registry=extension_registry,
        secret_cipher=secret_cipher,
        oauth_manager=oauth_manager,
        agent_runner=resolved_runner,
        web_searcher=web_searcher,
        event_broker=event_broker,
    )

    scheduler = (
        HeartbeatScheduler(
            deps=runtime_deps,
            interval_seconds=resolved_settings.heartbeat_interval_seconds,
        )
        if enable_scheduler
        else None
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if auto_create_tables:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        if scheduler is not None:
            scheduler.start()
        try:
            yield
        finally:
            if scheduler is not None:
                await scheduler.stop()
            if resolved_runner is not None:
                await resolved_runner.shutdown()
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
    application.include_router(companions_routes.router)
    application.include_router(dashboard_routes.router)
    application.include_router(triggers_routes.router)
    application.include_router(preferences_routes.router)
    application.include_router(memory_routes.router)
    application.include_router(chat_routes.router)
    application.include_router(events_routes.router)
    application.include_router(extensions_routes.router)
    application.include_router(heartbeat_routes.router)

    return application


app = create_app()
