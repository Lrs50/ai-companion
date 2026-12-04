from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import Settings
from ai_companion.entrypoints.api import create_app


async def test_health_endpoint_returns_ok() -> None:
    settings = Settings(
        app_version="0.1.0-test",
        database_url="sqlite+aiosqlite:///target/test.db",
    )
    application = create_app(settings=settings)

    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": "0.1.0-test",
        "database_dialect": "sqlite",
    }
