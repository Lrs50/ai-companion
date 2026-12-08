import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import Settings
from ai_companion.entrypoints.api import create_app


def _run_alembic(backend_dir: Path, db_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-x",
            "noop=1",
            "-c",
            str(backend_dir / "alembic.ini"),
            *args,
        ],
        cwd=backend_dir,
        env={**os.environ, "DATABASE_URL": db_url},
        capture_output=True,
        text=True,
        check=False,
    )


async def test_alembic_upgrade_head_runs_cleanly(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "migrated.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    result = _run_alembic(backend_dir, db_url, "upgrade", "head")
    assert result.returncode == 0, f"alembic failed: {result.stderr}\n{result.stdout}"

    with sqlite3.connect(db_file) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert {
            "chat_threads",
            "companion_actions",
            "card_triggers",
            "user_preferences",
        }.issubset(tables)

        chat_message_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(chat_messages)").fetchall()
        }
        assert {"thread_id", "attachments_json", "tool_badges_json"}.issubset(chat_message_cols)

        indexes = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }
        assert {
            "ix_chat_threads_user_updated",
            "ix_chat_messages_thread_id",
            "ix_companion_actions_user_thread",
            "ix_card_triggers_user_card",
        }.issubset(indexes)

    app = create_app(Settings(database_url=db_url), auto_create_tables=False)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "migrated@example.com",
                "password": "password123",
                "display_name": "Migrated",
            },
        )
        assert reg.status_code == 201


def test_alembic_0002_downgrade_and_reupgrade(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "downgrade.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    up = _run_alembic(backend_dir, db_url, "upgrade", "head")
    assert up.returncode == 0, f"upgrade failed: {up.stderr}\n{up.stdout}"

    down = _run_alembic(backend_dir, db_url, "downgrade", "0001_initial_core_tables")
    assert down.returncode == 0, f"downgrade failed: {down.stderr}\n{down.stdout}"

    with sqlite3.connect(db_file) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert tables.isdisjoint(
            {"chat_threads", "companion_actions", "card_triggers", "user_preferences"}
        )
        chat_message_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(chat_messages)").fetchall()
        }
        assert chat_message_cols.isdisjoint({"thread_id", "attachments_json", "tool_badges_json"})

    reup = _run_alembic(backend_dir, db_url, "upgrade", "head")
    assert reup.returncode == 0, f"re-upgrade failed: {reup.stderr}\n{reup.stdout}"
