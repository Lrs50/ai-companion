from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import REPO_ROOT, Settings
from ai_companion.entrypoints.api import create_app


@pytest.mark.asyncio
async def test_google_tasks_extension_workflow(tmp_path: Path) -> None:
    db_file = (tmp_path / "tasks.db").as_posix()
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
                "email": "tasks@example.com",
                "display_name": "Tasks User",
                "password": "password1234",
            },
        )
        assert reg.status_code == 201

        catalog = (await client.get("/api/extensions")).json()
        tasks_ext = next(
            (item for item in catalog if item["manifest"]["id"] == "google_tasks"),
            None,
        )
        assert tasks_ext is not None
        assert tasks_ext["oauth_configured"] is True
        assert (await client.get("/api/extensions/google_tasks/assets/icon.png")).status_code == 200

        created = await client.post(
            "/api/extensions/google_tasks/actions/create_task",
            json={"payload": {"title": "Ship Tasks", "list_id": "@default"}},
        )
        assert created.status_code == 200
        task_data = created.json()["data"]
        assert task_data["title"] == "Ship Tasks"
        assert task_data["completed"] is False

        list_res = await client.post(
            "/api/extensions/google_tasks/widgets/google_tasks.list/data",
            json={},
        )
        assert list_res.status_code == 200
        assert len(list_res.json()["payload"]["tasks"]) == 1

        kpi_before = await client.post(
            "/api/extensions/google_tasks/widgets/google_tasks.today/data",
            json={},
        )
        assert kpi_before.status_code == 200
        assert kpi_before.json()["payload"]["value"] == "1"

        toggled = await client.post(
            "/api/extensions/google_tasks/actions/toggle_task",
            json={"payload": {"id": task_data["id"], "completed": True}},
        )
        assert toggled.status_code == 200
        assert toggled.json()["data"]["completed"] is True

        kpi_after = await client.post(
            "/api/extensions/google_tasks/widgets/google_tasks.today/data",
            json={},
        )
        assert kpi_after.status_code == 200
        assert kpi_after.json()["payload"]["value"] == "0"

        deleted = await client.post(
            "/api/extensions/google_tasks/actions/delete_task",
            json={
                "payload": {
                    "id": task_data["id"],
                    "list_id": task_data["list_id"],
                    "google_id": task_data["google_id"],
                    "source": "local",
                }
            },
        )
        assert deleted.status_code == 200
        assert deleted.json()["data"]["deleted"] is True

        oauth_res = await client.get(
            "/api/extensions/google_tasks/oauth/start", follow_redirects=False
        )
        assert oauth_res.status_code == 302
        assert "auth%2Ftasks" in oauth_res.headers["location"]
