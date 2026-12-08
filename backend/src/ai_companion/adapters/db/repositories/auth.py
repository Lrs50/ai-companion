from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import SessionRow, UserRow
from ai_companion.adapters.db.repositories.common import ensure_utc
from ai_companion.domain.auth import User, UserSession, UserWithPassword
from ai_companion.domain.errors import ConflictError


def _row_to_user(row: UserRow) -> User:
    return User(
        id=row.id,
        email=row.email,
        display_name=row.display_name,
        created_at=ensure_utc(row.created_at),
    )


class SqlAuthRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_user_by_email(self, email: str) -> UserWithPassword | None:
        stmt = select(UserRow).where(UserRow.email == email)
        row = await self._session.scalar(stmt)
        if row is None:
            return None
        return UserWithPassword(
            id=row.id,
            email=row.email,
            display_name=row.display_name,
            password_hash=row.password_hash,
            created_at=ensure_utc(row.created_at),
        )

    async def get_user_by_id(self, user_id: str) -> User | None:
        row = await self._session.get(UserRow, user_id)
        return _row_to_user(row) if row is not None else None

    async def create_user(
        self,
        *,
        user_id: str,
        email: str,
        display_name: str,
        password_hash: str,
        created_at: datetime,
    ) -> User:
        row = UserRow(
            id=user_id,
            email=email,
            display_name=display_name,
            password_hash=password_hash,
            created_at=created_at,
        )
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("An account with this email already exists.") from exc
        return _row_to_user(row)

    async def create_session(self, session: UserSession) -> None:
        row = SessionRow(
            token_hash=session.token_hash,
            user_id=session.user_id,
            expires_at=session.expires_at,
            created_at=session.created_at,
        )
        self._session.add(row)
        await self._session.flush()

    async def get_user_by_session_hash(
        self,
        token_hash: str,
        *,
        now: datetime,
    ) -> User | None:
        stmt = (
            select(UserRow, SessionRow)
            .join(SessionRow, SessionRow.user_id == UserRow.id)
            .where(SessionRow.token_hash == token_hash)
        )
        result = (await self._session.execute(stmt)).first()
        if result is None:
            return None
        user_row, session_row = result
        if ensure_utc(session_row.expires_at) <= ensure_utc(now):
            await self._session.execute(
                delete(SessionRow).where(SessionRow.token_hash == token_hash)
            )
            await self._session.flush()
            return None
        return _row_to_user(user_row)

    async def delete_session(self, token_hash: str) -> None:
        await self._session.execute(delete(SessionRow).where(SessionRow.token_hash == token_hash))
        await self._session.flush()
