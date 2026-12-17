from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import REPO_ROOT, Settings
from ai_companion.entrypoints.api import create_app


@pytest.mark.asyncio
async def test_gmail_extension_workflow(tmp_path: Path) -> None:
    db_file = (tmp_path / "gmail.db").as_posix()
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
                "email": "gmail@example.com",
                "display_name": "Gmail User",
                "password": "password1234",
            },
        )
        assert reg.status_code == 201

        catalog = (await client.get("/api/extensions")).json()
        gmail = next((item for item in catalog if item["manifest"]["id"] == "gmail"), None)
        assert gmail is not None
        assert gmail["oauth_configured"] is True
        assert (await client.get("/api/extensions/gmail/assets/icon.png")).status_code == 200

        inbox_res = await client.post(
            "/api/extensions/gmail/widgets/gmail.inbox/data",
            json={"config": {"filter": "Unread"}},
        )
        assert inbox_res.status_code == 200
        assert inbox_res.json()["status"] == "empty"

        unread_kpi = await client.post(
            "/api/extensions/gmail/widgets/gmail.unread/data",
            json={},
        )
        assert unread_kpi.status_code == 200
        assert unread_kpi.json()["renderer"] == "kpi"
        assert unread_kpi.json()["payload"]["value"] == "—"

        oauth_res = await client.get("/api/extensions/gmail/oauth/start", follow_redirects=False)
        assert oauth_res.status_code == 302
        assert "gmail.readonly" in oauth_res.headers["location"]
