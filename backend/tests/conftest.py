from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import Settings
from ai_companion.entrypoints.api import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    db_file = (tmp_path / "test.db").as_posix()
    return Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        gemini_key="",
        gemini_api_key="",
    )


@pytest.fixture
async def client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as async_client,
    ):
        yield async_client
