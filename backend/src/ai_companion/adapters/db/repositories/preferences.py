from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import UserPreferencesRow
from ai_companion.adapters.db.repositories.common import ensure_utc
from ai_companion.domain.preferences import UserPreferences


def _row_to_preferences(row: UserPreferencesRow) -> UserPreferences:
    return UserPreferences(
        user_id=row.user_id,
        active_companion_id=row.active_companion_id,
        quiet_hours_start=row.quiet_hours_start,
        quiet_hours_end=row.quiet_hours_end,
        chat_model=row.chat_model,
        heartbeat_model=row.heartbeat_model,
        updated_at=ensure_utc(row.updated_at),
    )


class SqlPreferencesRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_preferences(self, user_id: str) -> UserPreferences | None:
        row = await self._session.get(UserPreferencesRow, user_id)
        return _row_to_preferences(row) if row is not None else None

    async def upsert_preferences(self, prefs: UserPreferences) -> UserPreferences:
        row = await self._session.get(UserPreferencesRow, prefs.user_id)
        if row is None:
            row = UserPreferencesRow(
                user_id=prefs.user_id,
                active_companion_id=prefs.active_companion_id,
                quiet_hours_start=prefs.quiet_hours_start,
                quiet_hours_end=prefs.quiet_hours_end,
                chat_model=prefs.chat_model,
                heartbeat_model=prefs.heartbeat_model,
                updated_at=prefs.updated_at,
            )
            self._session.add(row)
        else:
            row.active_companion_id = prefs.active_companion_id
            row.quiet_hours_start = prefs.quiet_hours_start
            row.quiet_hours_end = prefs.quiet_hours_end
            row.chat_model = prefs.chat_model
            row.heartbeat_model = prefs.heartbeat_model
            row.updated_at = prefs.updated_at
        await self._session.flush()
        return _row_to_preferences(row)
