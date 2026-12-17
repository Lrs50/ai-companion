import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import Settings
from ai_companion.domain.agent import AgentEvent, AgentTurnRequest, ToolExecutor, ToolSchema
from ai_companion.entrypoints.api import create_app


class _CapturingAgentRunner:
    def __init__(self) -> None:
        self.last_request: AgentTurnRequest | None = None
        self.tool_result_summary: str | None = None

    async def stream_turn(
        self,
        request: AgentTurnRequest,
        tool_executor: ToolExecutor,
    ) -> AsyncIterator[AgentEvent]:
        self.last_request = request
        result = await tool_executor.execute_tool(
            tool_name="ext_sample_count_items",
            arguments={},
        )
        self.tool_result_summary = result.summary
        yield AgentEvent(type="token", text=f"You have {result.data.get('count', 0)} item(s).")
        yield AgentEvent(type="done")

    async def prewarm(self, *, user_id: str, model: str, tools: list[ToolSchema]) -> None:
        _ = (user_id, model, tools)

    async def abort_turn(self, *, user_id: str) -> bool:
        _ = user_id
        return False

    async def shutdown(self) -> None:
        return None


def _create_sample_extension(root: Path) -> None:
    ext_dir = root / "sample"
    (ext_dir / "assets").mkdir(parents=True)
    (ext_dir / "assets" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (ext_dir / "manifest.json").write_text(
        json.dumps(
            {
                "id": "sample",
                "name": "Sample",
                "description": "Sample extension for API tests.",
                "pixel_icon": "assets/icon.png",
                "auth": {
                    "type": "oauth2",
                    "provider": "google",
                    "scopes": ["https://www.googleapis.com/auth/calendar.readonly"],
                    "optional": True,
                },
                "config_fields": [
                    {"key": "api_key", "label": "API Key", "type": "secret", "required": False},
                    {"key": "label", "label": "Label", "type": "text", "default": "Main"},
                ],
                "widgets": [
                    {
                        "id": "sample.feed",
                        "name": "Sample Feed",
                        "renderer": "list",
                        "config_schema": {
                            "limit": {"type": "number", "label": "Limit", "default": 5}
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (ext_dir / "extension.py").write_text(
        "\n".join(
            [
                "from datetime import datetime",
                "from ai_companion.domain.sdk import (",
                "    ExtensionContext, ListItem, ListWidget, RecordInput, WorldStateSlice,",
                "    agent_tool, summarize, sync, widget, widget_action,",
                ")",
                "@sync",
                "async def sync_sample(ctx: ExtensionContext, now: datetime) -> None:",
                "    await ctx.records.upsert(",
                "        RecordInput(",
                "            record_type='item',",
                "            external_id='seed-1',",
                "            occurred_at=now,",
                "            payload={'title': 'Synced item'},",
                "        )",
                "    )",
                "@summarize",
                "async def summarize_sample(",
                "    ctx: ExtensionContext, now: datetime",
                ") -> WorldStateSlice:",
                "    _ = now",
                "    rows = await ctx.records.query(record_type='item', limit=20)",
                "    return WorldStateSlice(",
                "        summary=f'Sample has {len(rows)} tracked item(s).',",
                "        metrics={'count': len(rows)},",
                "    )",
                "@widget('sample.feed')",
                "async def feed_widget(",
                "    ctx: ExtensionContext, config: dict[str, object], now: datetime",
                ") -> ListWidget:",
                "    _ = (config, now)",
                "    rows = await ctx.records.query(record_type='item', limit=10)",
                "    return ListWidget(",
                "        items=[",
                "            ListItem(id=r.external_id, title=str(r.payload['title']))",
                "            for r in rows",
                "        ]",
                "    )",
                "@widget_action('add_item')",
                "async def add_item(",
                "    ctx: ExtensionContext, payload: dict[str, object], now: datetime",
                ") -> dict[str, object]:",
                "    title = str(payload.get('title', 'Untitled'))",
                '    ext_id = f\'manual-{title.lower().replace(" ", "-")}\'',
                "    await ctx.records.upsert(",
                "        RecordInput(",
                "            record_type='item',",
                "            external_id=ext_id,",
                "            occurred_at=now,",
                "            payload={'title': title},",
                "        )",
                "    )",
                "    return {'id': ext_id, 'title': title}",
                "@agent_tool",
                "async def count_items(ctx: ExtensionContext) -> dict[str, object]:",
                "    '''Count tracked sample items.'''",
                "    rows = await ctx.records.query(record_type='item', limit=50)",
                "    return {'count': len(rows), 'summary': f'Found {len(rows)} sample items.'}",
            ]
        ),
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_extensions_api_end_to_end_and_nebi_integration(tmp_path: Path) -> None:
    ext_root = tmp_path / "extensions"
    _create_sample_extension(ext_root)
    db_file = (tmp_path / "ext_api.db").as_posix()
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        extensions_root_dir=ext_root.as_posix(),
        encryption_key_file=(tmp_path / ".key").as_posix(),
        oauth_google_client_id="google-cid",
        oauth_google_client_secret="google-csec",
        gemini_key="",
        gemini_api_key="",
    )
    runner = _CapturingAgentRunner()
    app = create_app(settings, agent_runner=runner, enable_scheduler=False)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "ext@example.com",
                "display_name": "Ext User",
                "password": "password1234",
            },
        )
        assert reg.status_code == 201

        # 1. List catalog
        cat_res = await client.get("/api/extensions")
        assert cat_res.status_code == 200
        catalog = cat_res.json()
        assert len(catalog) == 1
        assert catalog[0]["manifest"]["id"] == "sample"
        assert catalog[0]["oauth_configured"] is True
        assert catalog[0]["state"]["enabled"] is False

        # 2. Save config + secret (secret never echoed back)
        cfg_res = await client.put(
            "/api/extensions/sample/config",
            json={"enabled": True, "config": {"label": "Work"}, "secrets": {"api_key": "top-sec"}},
        )
        assert cfg_res.status_code == 200
        cfg_body = cfg_res.json()
        assert cfg_body["state"]["enabled"] is True
        assert cfg_body["state"]["config"] == {"label": "Work"}
        assert cfg_body["state"]["configured_secret_keys"] == ["api_key"]
        assert "top-sec" not in cfg_res.text

        # 3. Manual sync + widget data + widget action
        sync_res = await client.post("/api/extensions/sample/sync")
        assert sync_res.status_code == 200
        assert sync_res.json()["sync_status"] == "ok"
        assert "1 tracked item" in sync_res.json()["summary"]

        action_res = await client.post(
            "/api/extensions/sample/actions/add_item",
            json={"payload": {"title": "Dentist"}},
        )
        assert action_res.status_code == 200
        assert action_res.json()["ok"] is True

        data_res = await client.post("/api/extensions/sample/widgets/sample.feed/data", json={})
        assert data_res.status_code == 200
        data_body = data_res.json()
        assert data_body["status"] == "ready"
        assert len(data_body["payload"]["items"]) == 2

        # 4. Dashboard card creation for extension widget + unknown widget rejection
        spaces = (await client.get("/api/spaces")).json()
        space_id = spaces[0]["id"]
        card_res = await client.post(
            f"/api/spaces/{space_id}/cards",
            json={"widget_id": "sample.feed", "x": 0, "y": 0, "w": 4, "h": 3},
        )
        assert card_res.status_code == 201
        card_body = card_res.json()
        assert card_body["extension_id"] == "sample"
        assert card_body["config"]["title"] == "Sample Feed"
        assert card_body["config"]["widget_config"] == {"limit": 5}

        bad_card = await client.post(
            f"/api/spaces/{space_id}/cards",
            json={"widget_id": "unknown.widget", "x": 0, "y": 0, "w": 4, "h": 3},
        )
        assert bad_card.status_code == 422

        # 5. OAuth start redirect + asset serving + traversal protection
        oauth_res = await client.get("/api/extensions/sample/oauth/start", follow_redirects=False)
        assert oauth_res.status_code == 302
        location = oauth_res.headers["location"]
        assert "accounts.google.com" in location
        assert "code_challenge_method=S256" in location

        asset_ok = await client.get("/api/extensions/sample/assets/icon.png")
        assert asset_ok.status_code == 200
        asset_traversal = await client.get("/api/extensions/sample/assets/../manifest.json")
        assert asset_traversal.status_code == 404

        # 6. Nebi receives extension tool + WorldStateSlice in system prompt
        chat_res = await client.post(
            "/api/chat/messages",
            json={"content": "How many sample items do I have?", "surface": "chat_page"},
        )
        assert chat_res.status_code == 201
        chat_body = chat_res.json()
        assert "2 item(s)" in chat_body["assistant_message"]["content"]
        assert "Checked Sample" in chat_body["assistant_message"]["tool_badges"]
        assert runner.last_request is not None
        assert "## Connected Extensions" in runner.last_request.system_prompt
        assert "Sample has 2 tracked item(s)." in runner.last_request.system_prompt
        tool_names = [t.name for t in runner.last_request.tools]
        assert "ext_sample_count_items" in tool_names


@pytest.mark.asyncio
async def test_extension_sync_logs_full_error_but_returns_simple_user_message(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ext_root = tmp_path / "extensions"
    ext_dir = ext_root / "broken"
    (ext_dir / "assets").mkdir(parents=True)
    (ext_dir / "assets" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (ext_dir / "manifest.json").write_text(
        json.dumps(
            {
                "id": "broken",
                "name": "Broken",
                "description": "Extension that raises a verbose upstream error.",
                "pixel_icon": "assets/icon.png",
                "widgets": [
                    {
                        "id": "broken.feed",
                        "name": "Broken Feed",
                        "renderer": "list",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (ext_dir / "extension.py").write_text(
        "\n".join(
            [
                "from datetime import datetime",
                "from ai_companion.domain.sdk import (",
                "    ExtensionContext, ListWidget, WorldStateSlice, summarize, sync, widget,",
                ")",
                "@sync",
                "async def sync_broken(ctx: ExtensionContext, now: datetime) -> None:",
                "    _ = (ctx, now)",
                "    raise RuntimeError(",
                "        'Upstream API failed (HTTP 403): project 999999 disabled at https://internal.example/enable'",
                "    )",
                "@summarize",
                "async def summarize_broken(",
                "    ctx: ExtensionContext, now: datetime",
                ") -> WorldStateSlice:",
                "    _ = (ctx, now)",
                "    return WorldStateSlice(summary='broken')",
                "@widget('broken.feed')",
                "async def feed_widget(",
                "    ctx: ExtensionContext, config: dict[str, object], now: datetime",
                ") -> ListWidget:",
                "    _ = (ctx, config, now)",
                "    return ListWidget(items=[])",
            ]
        ),
        encoding="utf-8",
    )

    db_file = (tmp_path / "ext_err.db").as_posix()
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        extensions_root_dir=ext_root.as_posix(),
        encryption_key_file=(tmp_path / ".key").as_posix(),
        gemini_key="",
        gemini_api_key="",
    )
    app = create_app(settings, agent_runner=_CapturingAgentRunner(), enable_scheduler=False)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "err@example.com",
                "display_name": "Err User",
                "password": "password1234",
            },
        )
        assert reg.status_code == 201

        with caplog.at_level("ERROR"):
            sync_res = await client.post("/api/extensions/broken/sync")
        assert sync_res.status_code == 200
        sync_body = sync_res.json()
        assert sync_body["sync_status"] == "error"
        assert sync_body["last_error"] == "Could not sync right now. Try again in a moment."
        assert "999999" not in sync_res.text
        assert "https://internal.example" not in sync_res.text

        # Full upstream error is logged in the backend terminal
        assert "project 999999 disabled at https://internal.example/enable" in caplog.text

        # Catalog and widget endpoints also return only the simple user message
        cat_res = await client.get("/api/extensions")
        assert cat_res.status_code == 200
        assert cat_res.json()[0]["state"]["last_error"] == (
            "Could not sync right now. Try again in a moment."
        )
        assert "999999" not in cat_res.text

        widget_res = await client.post("/api/extensions/broken/widgets/broken.feed/data", json={})
        assert widget_res.status_code == 200
        widget_body = widget_res.json()
        assert widget_body["status"] == "error"
        assert widget_body["error_message"] == "Could not sync right now. Try again in a moment."
        assert "999999" not in widget_res.text


@pytest.mark.asyncio
async def test_sync_all_extensions_endpoint(tmp_path: Path) -> None:
    ext_root = tmp_path / "extensions"
    for ext_id in ("alpha", "beta"):
        ext_dir = ext_root / ext_id
        (ext_dir / "assets").mkdir(parents=True)
        (ext_dir / "assets" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (ext_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "id": ext_id,
                    "name": ext_id.title(),
                    "description": f"{ext_id} test extension",
                    "pixel_icon": "assets/icon.png",
                    "widgets": [],
                }
            ),
            encoding="utf-8",
        )
        (ext_dir / "extension.py").write_text(
            "\n".join(
                [
                    "from datetime import datetime",
                    "from ai_companion.domain.sdk import (",
                    "    ExtensionContext, WorldStateSlice, summarize, sync,",
                    ")",
                    "@sync",
                    f"async def sync_{ext_id}(ctx: ExtensionContext, now: datetime) -> None:",
                    "    _ = (ctx, now)",
                    "    return None",
                    "@summarize",
                    f"async def sum_{ext_id}(",
                    "    ctx: ExtensionContext, now: datetime",
                    ") -> WorldStateSlice:",
                    "    _ = (ctx, now)",
                    f"    return WorldStateSlice(summary='{ext_id}')",
                ]
            ),
            encoding="utf-8",
        )

    db_file = (tmp_path / "ext_sync_all.db").as_posix()
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        extensions_root_dir=ext_root.as_posix(),
        encryption_key_file=(tmp_path / ".key").as_posix(),
        gemini_key="",
        gemini_api_key="",
    )
    app = create_app(settings, agent_runner=_CapturingAgentRunner(), enable_scheduler=False)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "syncall@example.com",
                "display_name": "Sync All User",
                "password": "password1234",
            },
        )
        assert reg.status_code == 201

        enable_alpha = await client.put("/api/extensions/alpha/config", json={"enabled": True})
        assert enable_alpha.status_code == 200
        disable_beta = await client.put("/api/extensions/beta/config", json={"enabled": False})
        assert disable_beta.status_code == 200

        sync_all_res = await client.post("/api/extensions/sync")
        assert sync_all_res.status_code == 200
        results = sync_all_res.json()
        assert len(results) == 1
        assert results[0]["extension_id"] == "alpha"
        assert results[0]["sync_status"] == "ok"
        assert results[0]["last_synced_at"] is not None


class _WritingToolRunner(_CapturingAgentRunner):
    async def stream_turn(
        self,
        request: AgentTurnRequest,
        tool_executor: ToolExecutor,
    ) -> AsyncIterator[AgentEvent]:
        self.last_request = request
        result = await tool_executor.execute_tool(
            tool_name="ext_sample_write_item",
            arguments={"title": "Written during stream"},
        )
        assert result.ok, result.summary
        yield AgentEvent(type="token", text=result.summary)
        yield AgentEvent(type="done")


@pytest.mark.asyncio
async def test_chat_stream_extension_tool_write_does_not_deadlock_sqlite(tmp_path: Path) -> None:
    ext_root = tmp_path / "extensions"
    _create_sample_extension(ext_root)
    ext_py = ext_root / "sample" / "extension.py"
    ext_py.write_text(
        ext_py.read_text(encoding="utf-8")
        + "\n"
        + "\n".join(
            [
                "@agent_tool",
                "async def write_item(ctx: ExtensionContext, title: str) -> dict[str, object]:",
                "    '''Delete and upsert an extension record during chat streaming.'''",
                "    await ctx.records.delete('seed-1')",
                "    await ctx.records.upsert(",
                "        RecordInput(",
                "            record_type='item',",
                "            external_id='written-1',",
                "            occurred_at=ctx.now(),",
                "            payload={'title': title},",
                "        )",
                "    )",
                "    return {'summary': f'Saved {title}.'}",
            ]
        ),
        encoding="utf-8",
    )

    db_file = (tmp_path / "ext_stream_write.db").as_posix()
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        extensions_root_dir=ext_root.as_posix(),
        encryption_key_file=(tmp_path / ".key").as_posix(),
        gemini_key="",
        gemini_api_key="",
    )
    app = create_app(settings, agent_runner=_WritingToolRunner(), enable_scheduler=False)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "streamwrite@example.com",
                "display_name": "Stream Write User",
                "password": "password1234",
            },
        )
        assert reg.status_code == 201
        await client.put("/api/extensions/sample/config", json={"enabled": True})
        await client.post("/api/extensions/sample/sync")

        threads = (await client.get("/api/chat/threads")).json()
        thread_id = threads[0]["id"]
        stream_res = await client.post(
            f"/api/chat/threads/{thread_id}/stream",
            json={"content": "Write an item now", "surface": "chat_page"},
        )
        assert stream_res.status_code == 200
        assert "Saved Written during stream." in stream_res.text
