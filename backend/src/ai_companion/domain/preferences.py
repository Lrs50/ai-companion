from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, Field


class UserPreferences(BaseModel):
    user_id: str
    active_companion_id: str = "nebi"
    quiet_hours_start: str | None = "23:00"
    quiet_hours_end: str | None = "07:00"
    chat_model: str | None = None
    heartbeat_model: str | None = None
    updated_at: datetime


class UpdatePreferencesRequest(BaseModel):
    active_companion_id: str | None = Field(default=None, min_length=1, max_length=64)
    quiet_hours_start: str | None = Field(default=None, max_length=5)
    quiet_hours_end: str | None = Field(default=None, max_length=5)
    chat_model: str | None = Field(default=None, max_length=120)
    heartbeat_model: str | None = Field(default=None, max_length=120)


class PreferencesRepository(Protocol):
    async def get_preferences(self, user_id: str) -> UserPreferences | None: ...
    async def upsert_preferences(self, prefs: UserPreferences) -> UserPreferences: ...
