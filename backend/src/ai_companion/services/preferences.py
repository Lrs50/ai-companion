from datetime import datetime

from ai_companion.domain.companion import CompanionCatalog
from ai_companion.domain.errors import ValidationError
from ai_companion.domain.preferences import (
    PreferencesRepository,
    UpdatePreferencesRequest,
    UserPreferences,
)


def _validate_hhmm(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if len(cleaned) != 5 or cleaned[2] != ":":
        raise ValidationError(f"{field_name} must be formatted as HH:MM (24-hour).")
    hour_str, minute_str = cleaned[:2], cleaned[3:]
    if not (hour_str.isdigit() and minute_str.isdigit()):
        raise ValidationError(f"{field_name} must be formatted as HH:MM (24-hour).")
    hour = int(hour_str)
    minute = int(minute_str)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValidationError(f"{field_name} must be between 00:00 and 23:59.")
    return cleaned


class PreferencesService:
    def __init__(
        self,
        repo: PreferencesRepository,
        companion_catalog: CompanionCatalog,
    ) -> None:
        self._repo = repo
        self._companion_catalog = companion_catalog

    async def get_preferences(
        self,
        *,
        user_id: str,
        now: datetime,
    ) -> UserPreferences:
        stored = await self._repo.get_preferences(user_id)
        if stored is not None:
            return stored
        return UserPreferences(
            user_id=user_id,
            active_companion_id="nebi",
            updated_at=now,
        )

    async def update_preferences(
        self,
        *,
        user_id: str,
        payload: UpdatePreferencesRequest,
        now: datetime,
    ) -> UserPreferences:
        current = await self.get_preferences(user_id=user_id, now=now)
        fields_set = payload.model_fields_set

        active_companion_id = current.active_companion_id
        if "active_companion_id" in fields_set and payload.active_companion_id is not None:
            candidate_id = payload.active_companion_id.strip()
            if not candidate_id or self._companion_catalog.get_companion(candidate_id) is None:
                raise ValidationError(f"Unknown companion '{payload.active_companion_id}'.")
            active_companion_id = candidate_id

        quiet_hours_start = current.quiet_hours_start
        if "quiet_hours_start" in fields_set:
            if payload.quiet_hours_start is None or not payload.quiet_hours_start.strip():
                quiet_hours_start = None
            else:
                quiet_hours_start = _validate_hhmm(payload.quiet_hours_start, "quiet_hours_start")

        quiet_hours_end = current.quiet_hours_end
        if "quiet_hours_end" in fields_set:
            if payload.quiet_hours_end is None or not payload.quiet_hours_end.strip():
                quiet_hours_end = None
            else:
                quiet_hours_end = _validate_hhmm(payload.quiet_hours_end, "quiet_hours_end")

        chat_model = current.chat_model
        if "chat_model" in fields_set:
            chat_model = (
                payload.chat_model.strip() or None if payload.chat_model is not None else None
            )

        heartbeat_model = current.heartbeat_model
        if "heartbeat_model" in fields_set:
            heartbeat_model = (
                payload.heartbeat_model.strip() or None
                if payload.heartbeat_model is not None
                else None
            )

        updated = UserPreferences(
            user_id=user_id,
            active_companion_id=active_companion_id,
            quiet_hours_start=quiet_hours_start,
            quiet_hours_end=quiet_hours_end,
            chat_model=chat_model,
            heartbeat_model=heartbeat_model,
            updated_at=now,
        )
        return await self._repo.upsert_preferences(updated)
