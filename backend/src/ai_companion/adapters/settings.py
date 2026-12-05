from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DB_PATH = (REPO_ROOT / "target" / "companion.db").as_posix()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_version: str = "0.1.0"
    database_url: str = Field(default=f"sqlite+aiosqlite:///{DEFAULT_DB_PATH}")
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    session_cookie_name: str = "ai_companion_session"
    session_ttl_days: int = 14
    session_cookie_secure: bool = False

    @property
    def database_dialect(self) -> str:
        scheme = self.database_url.split("://", maxsplit=1)[0]
        return scheme.split("+", maxsplit=1)[0]
