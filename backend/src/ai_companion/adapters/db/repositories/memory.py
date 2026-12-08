import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import UserMemoryRow
from ai_companion.adapters.db.repositories.common import ensure_utc
from ai_companion.domain.memory import UserMemory


def _row_to_memory(row: UserMemoryRow) -> UserMemory:
    return UserMemory(
        user_id=row.user_id,
        category=row.category,
        content_md=row.content_md,
        updated_at=ensure_utc(row.updated_at),
    )


class SqlMemoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_memories(self, user_id: str) -> list[UserMemory]:
        stmt = (
            select(UserMemoryRow)
            .where(UserMemoryRow.user_id == user_id)
            .order_by(UserMemoryRow.category.asc())
        )
        rows = (await self._session.scalars(stmt)).all()
        return [_row_to_memory(row) for row in rows]

    async def get_memory(self, *, user_id: str, category: str) -> UserMemory | None:
        stmt = select(UserMemoryRow).where(
            UserMemoryRow.user_id == user_id,
            UserMemoryRow.category == category,
        )
        row = await self._session.scalar(stmt)
        return _row_to_memory(row) if row is not None else None

    async def upsert_memory(
        self,
        *,
        user_id: str,
        category: str,
        content_md: str,
        updated_at: datetime,
    ) -> UserMemory:
        stmt = select(UserMemoryRow).where(
            UserMemoryRow.user_id == user_id,
            UserMemoryRow.category == category,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            row = UserMemoryRow(
                id=str(uuid.uuid4()),
                user_id=user_id,
                category=category,
                content_md=content_md,
                updated_at=updated_at,
            )
            self._session.add(row)
        else:
            row.content_md = content_md
            row.updated_at = updated_at
        await self._session.flush()
        return _row_to_memory(row)

    async def delete_memory(self, *, user_id: str, category: str) -> bool:
        stmt = select(UserMemoryRow).where(
            UserMemoryRow.user_id == user_id,
            UserMemoryRow.category == category,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.flush()
        return True
