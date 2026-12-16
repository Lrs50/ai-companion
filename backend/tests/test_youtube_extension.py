from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import REPO_ROOT, Settings
from ai_companion.entrypoints.api import create_app


@pytest.mark.asyncio
async def test_youtube_extension_workflow(tmp_path: Path) -> None:
    db_file = (tmp_path / "youtube.db").as_posix()
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        extensions_root_dir=(REPO_ROOT / "extensions").as_posix(),
        encryption_key_file=(tmp_path / ".key").as_posix(),
        oauth_google_client_id="g-cid",
        oauth_google_client_secret="g-csec",
        gemini_key="",
        gemini_api_key="",
    )
    app = create_app(settings, enable_scheduler=False)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "yt@example.com",
                "display_name": "YouTube User",
                "password": "password1234",
            },
        )
        assert reg.status_code == 201

        catalog = (await client.get("/api/extensions")).json()
        youtube = next((item for item in catalog if item["manifest"]["id"] == "youtube"), None)
        assert youtube is not None
        assert youtube["oauth_configured"] is True
        assert (await client.get("/api/extensions/youtube/assets/icon.png")).status_code == 200

        yt_res = await client.post(
            "/api/extensions/youtube/widgets/youtube.feed/data",
            json={},
        )
        assert yt_res.status_code == 200
        assert yt_res.json()["status"] == "empty"

        oauth_res = await client.get("/api/extensions/youtube/oauth/start", follow_redirects=False)
        assert oauth_res.status_code == 302
        assert "youtube.readonly" in oauth_res.headers["location"]
