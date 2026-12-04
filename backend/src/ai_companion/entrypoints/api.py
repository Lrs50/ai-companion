from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ai_companion.adapters.settings import Settings
from ai_companion.domain.health import HealthStatus
from ai_companion.services.health import get_health


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or Settings()
    application = FastAPI(
        title="AI Companion",
        version=resolved_settings.app_version,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/health", response_model=HealthStatus)
    async def health() -> HealthStatus:
        return get_health(
            version=resolved_settings.app_version,
            database_dialect=resolved_settings.database_dialect,
        )

    return application


app = create_app()
