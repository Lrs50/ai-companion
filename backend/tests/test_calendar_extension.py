from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import REPO_ROOT, Settings
from ai_companion.entrypoints.api import create_app


@pytest.mark.asyncio
async def test_calendar_extension_local_workflow(tmp_path: Path) -> None:
    db_file = (tmp_path / "cal_ext.db").as_posix()
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        extensions_root_dir=(REPO_ROOT / "extensions").as_posix(),
        encryption_key_file=(tmp_path / ".key").as_posix(),
        oauth_google_client_id="cal-cid",
        oauth_google_client_secret="cal-csec",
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
                "email": "cal@example.com",
                "display_name": "Cal User",
                "password": "password1234",
            },
        )
        assert reg.status_code == 201

        catalog = (await client.get("/api/extensions")).json()
        cal_item = next((item for item in catalog if item["manifest"]["id"] == "calendar"), None)
        assert cal_item is not None
        assert cal_item["oauth_configured"] is True
        widget_ids = [w["id"] for w in cal_item["manifest"]["widgets"]]
        assert widget_ids == ["calendar.upcoming", "calendar.month"]

        # Icon asset serves cleanly
        icon_res = await client.get("/api/extensions/calendar/assets/icon.png")
        assert icon_res.status_code == 200
        assert icon_res.content.startswith(b"\x89PNG")

        # Empty state on calendar.upcoming before adding events
        empty_res = await client.post(
            "/api/extensions/calendar/widgets/calendar.upcoming/data",
            json={"config": {"days_ahead": "7"}},
        )
        assert empty_res.status_code == 200
        assert empty_res.json()["status"] == "empty"

        # Fetch month view to get today's UTC date, then create an event via widget_action
        month_res = await client.post(
            "/api/extensions/calendar/widgets/calendar.month/data",
            json={},
        )
        assert month_res.status_code == 200
        today_iso = month_res.json()["payload"]["today"]

        create_res = await client.post(
            "/api/extensions/calendar/actions/create_event",
            json={"payload": {"title": "Design Review", "date": today_iso, "time": "23:30"}},
        )
        assert create_res.status_code == 200
        created_event = create_res.json()["data"]
        assert created_event["title"] == "Design Review"
        assert created_event["source"] == "local"

        # Verify event now appears in both calendar.upcoming and calendar.month
        upcoming_res = await client.post(
            "/api/extensions/calendar/widgets/calendar.upcoming/data",
            json={"config": {"days_ahead": "7"}},
        )
        assert upcoming_res.status_code == 200
        assert upcoming_res.json()["status"] == "ready"
        assert upcoming_res.json()["payload"]["items"][0]["title"] == "Design Review"

        month_after = await client.post(
            "/api/extensions/calendar/widgets/calendar.month/data",
            json={},
        )
        assert len(month_after.json()["payload"]["events"]) == 1

        # Delete event via widget_action
        del_res = await client.post(
            "/api/extensions/calendar/actions/delete_event",
            json={"payload": {"id": created_event["id"], "source": "local"}},
        )
        assert del_res.status_code == 200
        assert del_res.json()["data"]["deleted"] is True

        # Add both calendar cards to dashboard space
        spaces = (await client.get("/api/spaces")).json()
        space_id = spaces[0]["id"]
        c1 = await client.post(
            f"/api/spaces/{space_id}/cards",
            json={"widget_id": "calendar.upcoming", "x": 0, "y": 0, "w": 4, "h": 3},
        )
        c2 = await client.post(
            f"/api/spaces/{space_id}/cards",
            json={"widget_id": "calendar.month", "x": 4, "y": 0, "w": 5, "h": 5},
        )
        assert c1.status_code == 201 and c1.json()["extension_id"] == "calendar"
        assert c2.status_code == 201 and c2.json()["extension_id"] == "calendar"
