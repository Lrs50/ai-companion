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
    gemini_key: str = ""
    gemini_api_key: str = ""
    pi_binary: str = "pi"
    default_chat_model: str = "gemini-flash-latest"
    default_heartbeat_model: str = "gemini-flash-lite-latest"
    pi_idle_timeout_seconds: int = 300
    pi_turn_timeout_seconds: int = 120
    heartbeat_interval_seconds: int = 60
    companion_root_dir: str = Field(default_factory=lambda: (REPO_ROOT / "companion").as_posix())
    extensions_root_dir: str = Field(default_factory=lambda: (REPO_ROOT / "extensions").as_posix())
    pi_sessions_dir: str = Field(
        default_factory=lambda: (REPO_ROOT / "target" / "pi_sessions").as_posix()
    )
    encryption_key: str = ""
    encryption_key_file: str = Field(
        default_factory=lambda: (REPO_ROOT / "target" / ".encryption_key").as_posix()
    )
    oauth_redirect_base_url: str = "http://localhost:5173"
    oauth_google_client_id: str = ""
    oauth_google_client_secret: str = ""
    oauth_github_client_id: str = ""
    oauth_github_client_secret: str = ""

    def get_oauth_client_credentials(self, provider: str) -> tuple[str, str] | None:
        if provider == "google" and self.oauth_google_client_id and self.oauth_google_client_secret:
            return (self.oauth_google_client_id, self.oauth_google_client_secret)
        if provider == "github" and self.oauth_github_client_id and self.oauth_github_client_secret:
            return (self.oauth_github_client_id, self.oauth_github_client_secret)
        return None

    @property
    def resolved_gemini_api_key(self) -> str:
        return self.gemini_api_key or self.gemini_key

    @property
    def database_dialect(self) -> str:
        scheme = self.database_url.split("://", maxsplit=1)[0]
        return scheme.split("+", maxsplit=1)[0]
