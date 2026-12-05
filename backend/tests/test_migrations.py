import os
import subprocess
import sys
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.settings import Settings
from ai_companion.entrypoints.api import create_app


async def test_alembic_upgrade_head_runs_cleanly(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    db_path = (tmp_path / "migrated.db").as_posix()
    db_url = f"sqlite+aiosqlite:///{db_path}"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-x",
            "noop=1",
            "-c",
            str(backend_dir / "alembic.ini"),
            "upgrade",
            "head",
        ],
        cwd=backend_dir,
        env={**os.environ, "DATABASE_URL": db_url},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"alembic failed: {result.stderr}\n{result.stdout}"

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
