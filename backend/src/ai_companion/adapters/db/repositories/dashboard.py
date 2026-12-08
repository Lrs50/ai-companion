from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import DashboardCardRow, DashboardSpaceRow
from ai_companion.adapters.db.repositories.common import ensure_utc
from ai_companion.domain.dashboard import CardConfig, CardLayoutItem, DashboardCard, DashboardSpace
from ai_companion.domain.errors import ConflictError


def _row_to_space(row: DashboardSpaceRow) -> DashboardSpace:
    return DashboardSpace(
        id=row.id,
        user_id=row.user_id,
        name=row.name,
        position=row.position,
        created_at=ensure_utc(row.created_at),
    )


def _row_to_card(row: DashboardCardRow) -> DashboardCard:
    return DashboardCard(
        id=row.id,
        user_id=row.user_id,
        space_id=row.space_id,
        extension_id=row.extension_id,
        widget_id=row.widget_id,
        x=row.x,
        y=row.y,
        w=row.w,
        h=row.h,
        config=CardConfig.model_validate_json(row.card_config_json),
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
    )


class SqlDashboardRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_spaces(self, user_id: str) -> list[DashboardSpace]:
        stmt = (
            select(DashboardSpaceRow)
            .where(DashboardSpaceRow.user_id == user_id)
            .order_by(DashboardSpaceRow.position.asc(), DashboardSpaceRow.created_at.asc())
        )
        rows = (await self._session.scalars(stmt)).all()
        return [_row_to_space(row) for row in rows]

    async def get_space(self, user_id: str, space_id: str) -> DashboardSpace | None:
        stmt = select(DashboardSpaceRow).where(
            DashboardSpaceRow.user_id == user_id,
            DashboardSpaceRow.id == space_id,
        )
        row = await self._session.scalar(stmt)
        return _row_to_space(row) if row is not None else None

    async def create_space(
        self,
        *,
        space_id: str,
        user_id: str,
        name: str,
        position: int,
        created_at: datetime,
    ) -> DashboardSpace:
        row = DashboardSpaceRow(
            id=space_id,
            user_id=user_id,
            name=name,
            position=position,
            created_at=created_at,
        )
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError(f"A workspace named '{name}' already exists.") from exc
        return _row_to_space(row)

    async def rename_space(
        self,
        *,
        user_id: str,
        space_id: str,
        name: str,
    ) -> DashboardSpace | None:
        stmt = select(DashboardSpaceRow).where(
            DashboardSpaceRow.user_id == user_id,
            DashboardSpaceRow.id == space_id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            return None
        row.name = name
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError(f"A workspace named '{name}' already exists.") from exc
        return _row_to_space(row)

    async def delete_space(self, *, user_id: str, space_id: str) -> bool:
        stmt = select(DashboardSpaceRow).where(
            DashboardSpaceRow.user_id == user_id,
            DashboardSpaceRow.id == space_id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.flush()
        return True

    async def list_cards(self, *, user_id: str, space_id: str) -> list[DashboardCard]:
        stmt = (
            select(DashboardCardRow)
            .where(
                DashboardCardRow.user_id == user_id,
                DashboardCardRow.space_id == space_id,
            )
            .order_by(DashboardCardRow.y.asc(), DashboardCardRow.x.asc())
        )
        rows = (await self._session.scalars(stmt)).all()
        return [_row_to_card(row) for row in rows]

    async def get_card(self, *, user_id: str, card_id: str) -> DashboardCard | None:
        stmt = select(DashboardCardRow).where(
            DashboardCardRow.user_id == user_id,
            DashboardCardRow.id == card_id,
        )
        row = await self._session.scalar(stmt)
        return _row_to_card(row) if row is not None else None

    async def create_card(self, card: DashboardCard) -> DashboardCard:
        row = DashboardCardRow(
            id=card.id,
            user_id=card.user_id,
            space_id=card.space_id,
            extension_id=card.extension_id,
            widget_id=card.widget_id,
            x=card.x,
            y=card.y,
            w=card.w,
            h=card.h,
            card_config_json=card.config.model_dump_json(),
            created_at=card.created_at,
            updated_at=card.updated_at,
        )
        self._session.add(row)
        await self._session.flush()
        return _row_to_card(row)

    async def update_card(
        self,
        *,
        user_id: str,
        card_id: str,
        x: int,
        y: int,
        w: int,
        h: int,
        config: CardConfig,
        updated_at: datetime,
    ) -> DashboardCard | None:
        stmt = select(DashboardCardRow).where(
            DashboardCardRow.user_id == user_id,
            DashboardCardRow.id == card_id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            return None
        row.x = x
        row.y = y
        row.w = w
        row.h = h
        row.card_config_json = config.model_dump_json()
        row.updated_at = updated_at
        await self._session.flush()
        return _row_to_card(row)

    async def delete_card(self, *, user_id: str, card_id: str) -> bool:
        stmt = select(DashboardCardRow).where(
            DashboardCardRow.user_id == user_id,
            DashboardCardRow.id == card_id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.flush()
        return True

    async def update_layout(
        self,
        *,
        user_id: str,
        space_id: str,
        items: list[CardLayoutItem],
        updated_at: datetime,
    ) -> list[DashboardCard]:
        by_id = {item.id: item for item in items}
        stmt = select(DashboardCardRow).where(
            DashboardCardRow.user_id == user_id,
            DashboardCardRow.space_id == space_id,
        )
        rows = (await self._session.scalars(stmt)).all()
        for row in rows:
            item = by_id.get(row.id)
            if item is not None:
                row.x = item.x
                row.y = item.y
                row.w = item.w
                row.h = item.h
                row.updated_at = updated_at
        await self._session.flush()
        return await self.list_cards(user_id=user_id, space_id=space_id)
