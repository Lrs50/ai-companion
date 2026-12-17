import ast
import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ai_companion.adapters.crypto import resolve_fernet_cipher
from ai_companion.adapters.db.base import Base, create_engine_and_sessionmaker
from ai_companion.adapters.db.models import UserRow
from ai_companion.adapters.db.repositories import SqlExtensionRepository
from ai_companion.adapters.extensions import (
    FileExtensionRegistry,
    HostExtensionContext,
    OAuthManager,
    load_extension_from_dir,
)
from ai_companion.adapters.settings import REPO_ROOT
from ai_companion.domain.errors import ValidationError
from ai_companion.domain.extensions import (
    StoredOAuthTokens,
    UserExtensionRowData,
    compute_slice_hash,
)
from ai_companion.domain.sdk import (
    ExtensionContext,
    RecordInput,
    WorldStateSlice,
    agent_tool,
    infer_tool_schema,
)

FORBIDDEN_EXTENSION_IMPORTS = frozenset(
    {
        "ai_companion.services",
        "ai_companion.adapters",
        "ai_companion.entrypoints",
        "sqlalchemy",
        "fastapi",
        "httpx",
        "cryptography",
        "alembic",
        "aiosqlite",
        "uvicorn",
    }
)


def _is_forbidden_import(module_name: str) -> bool:
    if module_name.startswith("ai_companion.") and not module_name.startswith(
        "ai_companion.domain"
    ):
        return True
    return any(
        module_name == blocked or module_name.startswith(f"{blocked}.")
        for blocked in FORBIDDEN_EXTENSION_IMPORTS
    )


def _check_python_file_imports(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _is_forbidden_import(alias.name):
                    violations.append(f"{py_file}: forbidden import '{alias.name}'")
        elif isinstance(node, ast.ImportFrom) and node.module and _is_forbidden_import(node.module):
            violations.append(f"{py_file}: forbidden import from '{node.module}'")
    return violations


def test_repo_extensions_obey_manifest_and_import_contracts() -> None:
    extensions_root = REPO_ROOT / "extensions"
    if not extensions_root.is_dir():
        return

    violations: list[str] = []
    for child in sorted(extensions_root.iterdir()):
        if not child.is_dir() or child.name.startswith((".", "_")):
            continue
        if not (child / "manifest.json").is_file():
            continue
        loaded = load_extension_from_dir(child)
        if not loaded.manifest.pixel_icon or not (child / loaded.manifest.pixel_icon).is_file():
            violations.append(f"{child}: missing pixel_icon asset")
        tests_dir = child / "tests"
        if not tests_dir.is_dir() or not any(tests_dir.glob("test_*.py")):
            violations.append(f"{child}: missing tests/test_*.py inside extension folder")
        for py_file in child.rglob("*.py"):
            if "tests" in py_file.relative_to(child).parts:
                continue
            violations.extend(_check_python_file_imports(py_file))

    assert not violations, "\n".join(violations)


def test_infer_tool_schema_from_type_hints() -> None:
    @agent_tool
    async def list_items(
        ctx: ExtensionContext,
        days_ahead: int = 7,
        mode: Literal["all", "upcoming"] = "upcoming",
        include_archived: bool = False,
        tag: str | None = None,
    ) -> list[str]:
        """List matching items for the user."""
        _ = (ctx, days_ahead, mode, include_archived, tag)
        return []

    schema = infer_tool_schema(list_items, extension_id="sample")
    assert schema.name == "ext_sample_list_items"
    assert schema.description == "List matching items for the user."
    props = schema.parameters["properties"]
    assert isinstance(props, dict)
    assert "ctx" not in props
    assert props["days_ahead"] == {"type": "integer", "default": 7}
    assert props["mode"] == {"type": "string", "enum": ["all", "upcoming"], "default": "upcoming"}
    assert props["include_archived"] == {"type": "boolean", "default": False}
    assert props["tag"] == {"type": "string", "default": None}
    assert schema.parameters["required"] == []


def test_fernet_cipher_auto_generates_and_reloads_key(tmp_path: Path) -> None:
    key_file = tmp_path / ".encryption_key"
    cipher_a = resolve_fernet_cipher("", key_file)
    assert key_file.is_file()

    token = cipher_a.encrypt_dict({"api_key": "secret-123"})
    assert "secret-123" not in token

    cipher_b = resolve_fernet_cipher("", key_file)
    assert cipher_b.decrypt_dict(token) == {"api_key": "secret-123"}

    other_cipher = resolve_fernet_cipher("", tmp_path / ".other_key")
    with pytest.raises(ValidationError):
        other_cipher.decrypt_dict(token)


def test_file_extension_registry_loads_and_validates_handlers(tmp_path: Path) -> None:
    ext_dir = tmp_path / "demo"
    (ext_dir / "assets").mkdir(parents=True)
    (ext_dir / "assets" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (ext_dir / "manifest.json").write_text(
        json.dumps(
            {
                "id": "demo",
                "name": "Demo",
                "description": "Demo extension",
                "auth": {
                    "type": "oauth2",
                    "provider": "google",
                    "scopes": ["https://www.googleapis.com/auth/calendar.readonly"],
                    "optional": True,
                },
                "widgets": [
                    {
                        "id": "demo.agenda",
                        "name": "Agenda",
                        "renderer": "list",
                    }
                ],
                "companion_states": [{"id": "demo:busy", "fallback": "alert"}],
            }
        ),
        encoding="utf-8",
    )
    (ext_dir / "extension.py").write_text(
        "\n".join(
            [
                "from datetime import datetime",
                "from ai_companion.domain.sdk import (",
                "    ExtensionContext, ListWidget, WorldStateSlice,",
                "    agent_tool, summarize, sync, widget, widget_action,",
                ")",
                "@sync",
                "async def do_sync(ctx: ExtensionContext, now: datetime) -> None:",
                "    _ = (ctx, now)",
                "@summarize",
                "async def do_sum(ctx: ExtensionContext, now: datetime) -> WorldStateSlice:",
                "    _ = (ctx, now)",
                "    return WorldStateSlice(summary='ok')",
                "@widget('demo.agenda')",
                "async def agenda(",
                "    ctx: ExtensionContext, cfg: dict[str, object], now: datetime",
                ") -> ListWidget:",
                "    _ = (ctx, cfg, now)",
                "    return ListWidget(items=[])",
                "@widget_action('ping')",
                "async def ping(",
                "    ctx: ExtensionContext, payload: dict[str, object], now: datetime",
                ") -> dict[str, object]:",
                "    _ = (ctx, payload, now)",
                "    return {'pong': True}",
                "@agent_tool",
                "async def check_demo(ctx: ExtensionContext, limit: int = 3) -> dict[str, int]:",
                "    '''Check demo records.'''",
                "    _ = ctx",
                "    return {'limit': limit}",
            ]
        ),
        encoding="utf-8",
    )

    registry = FileExtensionRegistry(tmp_path)
    loaded = registry.get("demo")
    assert loaded is not None
    assert loaded.sync_handler is not None
    assert loaded.summarize_handler is not None
    assert "demo.agenda" in loaded.widget_handlers
    assert "ping" in loaded.action_handlers
    assert len(loaded.tools) == 1
    assert loaded.tools[0].schema.name == "ext_demo_check_demo"

    owner = registry.find_widget_owner("demo.agenda")
    assert owner is not None
    assert owner[0].manifest.id == "demo"


def test_loader_rejects_missing_widget_handler(tmp_path: Path) -> None:
    ext_dir = tmp_path / "broken"
    (ext_dir / "assets").mkdir(parents=True)
    (ext_dir / "assets" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (ext_dir / "manifest.json").write_text(
        json.dumps(
            {
                "id": "broken",
                "name": "Broken",
                "widgets": [{"id": "broken.card", "name": "Card", "renderer": "kpi"}],
            }
        ),
        encoding="utf-8",
    )
    (ext_dir / "extension.py").write_text("x = 1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="missing @widget handler"):
        load_extension_from_dir(ext_dir)


def test_loader_enforces_minimal_extension_contract(tmp_path: Path) -> None:
    ext_dir = tmp_path / "minimal"
    (ext_dir / "assets").mkdir(parents=True)
    (ext_dir / "assets" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (ext_dir / "manifest.json").write_text(
        json.dumps({"id": "minimal", "name": "Minimal", "widgets": []}),
        encoding="utf-8",
    )
    (ext_dir / "extension.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must define a @sync handler"):
        load_extension_from_dir(ext_dir)

    (ext_dir / "extension.py").write_text(
        "\n".join(
            [
                "from datetime import datetime",
                "from ai_companion.domain.sdk import ExtensionContext, sync",
                "@sync",
                "async def do_sync(ctx: ExtensionContext, now: datetime) -> None:",
                "    _ = (ctx, now)",
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="must define a @summarize handler"):
        load_extension_from_dir(ext_dir)


@pytest.mark.asyncio
async def test_oauth_pkce_exchange_and_auto_refresh(tmp_path: Path) -> None:
    db_file = (tmp_path / "oauth.db").as_posix()
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        engine, expire_on_commit=False
    )

    now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    async with session_factory() as session:
        session.add(
            UserRow(
                id="user-1",
                email="u1@example.com",
                display_name="User One",
                password_hash="hash",
                created_at=now,
            )
        )
        await session.commit()

    ext_dir = tmp_path / "cal"
    (ext_dir / "assets").mkdir(parents=True)
    (ext_dir / "assets" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (ext_dir / "manifest.json").write_text(
        json.dumps(
            {
                "id": "cal",
                "name": "Calendar",
                "auth": {
                    "type": "oauth2",
                    "provider": "google",
                    "scopes": ["https://www.googleapis.com/auth/calendar.events"],
                },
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
                "async def do_sync(ctx: ExtensionContext, now: datetime) -> None:",
                "    _ = (ctx, now)",
                "@summarize",
                "async def do_sum(ctx: ExtensionContext, now: datetime) -> WorldStateSlice:",
                "    _ = (ctx, now)",
                "    return WorldStateSlice(summary='ok')",
            ]
        ),
        encoding="utf-8",
    )
    loaded = load_extension_from_dir(ext_dir)

    token_requests: list[dict[str, str]] = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        body = parse_qs(request.content.decode("utf-8"))
        flat = {k: v[0] for k, v in body.items()}
        token_requests.append(flat)
        if flat.get("grant_type") == "authorization_code":
            return httpx.Response(
                200,
                json={
                    "access_token": "access-initial",
                    "refresh_token": "refresh-1",
                    "expires_in": 30,
                    "token_type": "Bearer",
                },
            )
        return httpx.Response(
            200,
            json={
                "access_token": "access-refreshed",
                "expires_in": 3600,
                "token_type": "Bearer",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(mock_handler)) as mock_http:
        oauth_manager = OAuthManager(
            credentials_resolver=lambda p: ("cid-1", "csec-1") if p == "google" else None,
            http_client=mock_http,
        )
        auth_url = oauth_manager.start_flow(
            user_id="user-1",
            extension=loaded,
            redirect_uri="http://localhost:5173/api/extensions/oauth/callback",
            now=now,
        )
        parsed = parse_qs(urlparse(auth_url).query)
        assert parsed["client_id"] == ["cid-1"]
        assert parsed["code_challenge_method"] == ["S256"]
        assert parsed["access_type"] == ["offline"]
        state = parsed["state"][0]

        with pytest.raises(ValidationError):
            oauth_manager.consume_state(user_id="other-user", state=state, now=now)

        # Re-start for valid user
        auth_url_2 = oauth_manager.start_flow(
            user_id="user-1",
            extension=loaded,
            redirect_uri="http://localhost:5173/api/extensions/oauth/callback",
            now=now,
        )
        state_2 = parse_qs(urlparse(auth_url_2).query)["state"][0]
        flow = oauth_manager.consume_state(user_id="user-1", state=state_2, now=now)
        tokens = await oauth_manager.exchange_code(
            extension=loaded,
            flow=flow,
            code="auth-code-xyz",
            now=now,
        )
        assert tokens.access_token == "access-initial"
        assert tokens.refresh_token == "refresh-1"

        cipher = resolve_fernet_cipher("", tmp_path / ".key")
        repo = SqlExtensionRepository(session_factory)
        saved = await repo.upsert_user_extension(
            UserExtensionRowData(
                user_id="user-1",
                extension_id="cal",
                enabled=True,
                oauth_encrypted=cipher.encrypt(tokens.model_dump_json()),
                oauth_expires_at=tokens.expires_at,
                updated_at=now,
            )
        )

        # Near-expiry (expires_in=30 <= 60s threshold) triggers automatic refresh!
        ctx = HostExtensionContext(
            user_id="user-1",
            extension=loaded,
            user_row=saved,
            repo=repo,
            cipher=cipher,
            oauth_manager=oauth_manager,
            now_fn=lambda: now,
        )
        fresh_token = await ctx.oauth.access_token()
        assert fresh_token == "access-refreshed"
        assert len(token_requests) == 2
        assert token_requests[1]["grant_type"] == "refresh_token"
        assert token_requests[1]["refresh_token"] == "refresh-1"

        reloaded = await repo.get_user_extension(user_id="user-1", extension_id="cal")
        assert reloaded is not None and reloaded.oauth_encrypted is not None
        persisted_tokens = StoredOAuthTokens.model_validate(
            json.loads(cipher.decrypt(reloaded.oauth_encrypted))
        )
        assert persisted_tokens.access_token == "access-refreshed"
        assert persisted_tokens.refresh_token == "refresh-1"

    await engine.dispose()


@pytest.mark.asyncio
async def test_sql_extension_repository_tenant_isolation(tmp_path: Path) -> None:
    db_file = (tmp_path / "iso.db").as_posix()
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        engine, expire_on_commit=False
    )

    now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    async with session_factory() as session:
        session.add_all(
            [
                UserRow(
                    id="u-a",
                    email="a@example.com",
                    display_name="A",
                    password_hash="h",
                    created_at=now,
                ),
                UserRow(
                    id="u-b",
                    email="b@example.com",
                    display_name="B",
                    password_hash="h",
                    created_at=now,
                ),
            ]
        )
        await session.commit()

    repo = SqlExtensionRepository(session_factory)
    await repo.upsert_records(
        user_id="u-a",
        extension_id="calendar",
        records=[
            RecordInput(
                record_type="event",
                external_id="ev-1",
                occurred_at=now + timedelta(hours=1),
                payload={"title": "Standup"},
            ),
            RecordInput(
                record_type="event",
                external_id="ev-1",
                occurred_at=now + timedelta(hours=2),
                payload={"title": "Standup (moved)"},
            ),
        ],
        synced_at=now,
    )

    a_records = await repo.query_records(user_id="u-a", extension_id="calendar")
    b_records = await repo.query_records(user_id="u-b", extension_id="calendar")
    assert len(a_records) == 1
    assert a_records[0].payload["title"] == "Standup (moved)"
    assert b_records == []

    slice_data = WorldStateSlice(summary="1 event today", metrics={"count": 1})
    stored_slice = await repo.upsert_world_state_slice(
        user_id="u-a",
        extension_id="calendar",
        slice_data=slice_data,
        updated_at=now,
    )
    assert stored_slice.content_hash == compute_slice_hash(slice_data)
    assert await repo.list_world_state_slices(user_id="u-b") == []

    deleted = await repo.delete_record(user_id="u-b", extension_id="calendar", external_id="ev-1")
    assert deleted is False
    assert await repo.delete_record(user_id="u-a", extension_id="calendar", external_id="ev-1")

    await engine.dispose()


@pytest.mark.asyncio
async def test_sqlite_wal_handles_concurrent_world_state_slice_writes(tmp_path: Path) -> None:
    db_file = (tmp_path / "concurrent.db").as_posix()
    engine, session_factory = create_engine_and_sessionmaker(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    now = datetime(2026, 12, 16, 13, 0, tzinfo=UTC)
    async with session_factory() as session:
        session.add(
            UserRow(
                id="u-1",
                email="u1@example.com",
                display_name="User One",
                password_hash="hash",
                created_at=now,
            )
        )
        await session.commit()

    repo = SqlExtensionRepository(session_factory)
    await repo.upsert_world_state_slice(
        user_id="u-1",
        extension_id="gdrive",
        slice_data=WorldStateSlice(summary="initial", metrics={"count": 1}),
        updated_at=now,
    )

    results = await asyncio.gather(
        *[
            repo.upsert_world_state_slice(
                user_id="u-1",
                extension_id="gdrive",
                slice_data=WorldStateSlice(summary=f"update-{idx}", metrics={"count": idx}),
                updated_at=now + timedelta(seconds=idx),
            )
            for idx in range(10)
        ]
    )
    assert len(results) == 10
    await engine.dispose()


@pytest.mark.asyncio
async def test_query_records_order_desc_and_replace_records_by_type(tmp_path: Path) -> None:
    db_file = (tmp_path / "sync_order.db").as_posix()
    engine, session_factory = create_engine_and_sessionmaker(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    now = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
    async with session_factory() as session:
        session.add(
            UserRow(
                id="u-sync",
                email="sync@example.com",
                display_name="Sync User",
                password_hash="hash",
                created_at=now,
            )
        )
        await session.commit()

    repo = SqlExtensionRepository(session_factory)
    batch = [
        RecordInput(
            record_type="email",
            external_id=f"msg-{idx}",
            occurred_at=now + timedelta(minutes=idx),
            payload={"subject": f"Mail {idx}"},
        )
        for idx in range(25)
    ]
    batch.append(
        RecordInput(
            record_type="other",
            external_id="keep-me",
            occurred_at=now,
            payload={"label": "Other"},
        )
    )
    await repo.upsert_records(
        user_id="u-sync",
        extension_id="gmail",
        records=batch,
        synced_at=now,
    )

    newest = await repo.query_records(
        user_id="u-sync",
        extension_id="gmail",
        record_type="email",
        limit=5,
        order="desc",
    )
    assert [r.external_id for r in newest] == ["msg-24", "msg-23", "msg-22", "msg-21", "msg-20"]

    await repo.replace_records_by_type(
        user_id="u-sync",
        extension_id="gmail",
        record_type="email",
        records=[
            RecordInput(
                record_type="email",
                external_id="msg-24",
                occurred_at=now + timedelta(minutes=24),
                payload={"subject": "Mail 24 (read)"},
            ),
            RecordInput(
                record_type="email",
                external_id="msg-25",
                occurred_at=now + timedelta(minutes=25),
                payload={"subject": "Mail 25"},
            ),
        ],
        synced_at=now + timedelta(minutes=30),
    )

    after_replace = await repo.query_records(
        user_id="u-sync",
        extension_id="gmail",
        record_type="email",
        limit=50,
        order="desc",
    )
    assert [r.external_id for r in after_replace] == ["msg-25", "msg-24"]
    assert after_replace[1].payload["subject"] == "Mail 24 (read)"

    other_rows = await repo.query_records(
        user_id="u-sync",
        extension_id="gmail",
        record_type="other",
    )
    assert [r.external_id for r in other_rows] == ["keep-me"]

    await repo.replace_records_by_type(
        user_id="u-sync",
        extension_id="gmail",
        record_type="email",
        records=[],
        synced_at=now + timedelta(minutes=35),
    )
    assert (
        await repo.query_records(
            user_id="u-sync",
            extension_id="gmail",
            record_type="email",
        )
        == []
    )
    await engine.dispose()
