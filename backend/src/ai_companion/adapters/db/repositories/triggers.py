from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import CardTriggerRow
from ai_companion.adapters.db.repositories.common import ensure_utc
from ai_companion.domain.errors import NotFoundError
from ai_companion.domain.triggers import (
    CardTrigger,
    TriggerImportance,
    TriggerKind,
    TriggerSchedule,
)

_TRIGGER_KIND_ADAPTER: TypeAdapter[TriggerKind] = TypeAdapter(TriggerKind)
_TRIGGER_IMPORTANCE_ADAPTER: TypeAdapter[TriggerImportance] = TypeAdapter(TriggerImportance)


def _row_to_trigger(row: CardTriggerRow) -> CardTrigger:
    return CardTrigger(
        id=row.id,
        user_id=row.user_id,
        card_id=row.card_id,
        label=row.label,
        item_ref=row.item_ref,
        trigger_kind=_TRIGGER_KIND_ADAPTER.validate_python(row.trigger_kind),
        schedule=TriggerSchedule.model_validate_json(row.schedule_json),
        importance=_TRIGGER_IMPORTANCE_ADAPTER.validate_python(row.importance),
        enabled=row.enabled,
        last_fired_at=ensure_utc(row.last_fired_at) if row.last_fired_at is not None else None,
        created_at=ensure_utc(row.created_at),
    )


class SqlTriggerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_triggers_for_card(
        self,
        *,
        user_id: str,
        card_id: str,
    ) -> list[CardTrigger]:
        stmt = (
            select(CardTriggerRow)
            .where(
                CardTriggerRow.user_id == user_id,
                CardTriggerRow.card_id == card_id,
            )
            .order_by(CardTriggerRow.created_at.asc())
        )
        rows = (await self._session.scalars(stmt)).all()
        return [_row_to_trigger(row) for row in rows]

    async def list_triggers_for_user(self, *, user_id: str) -> list[CardTrigger]:
        stmt = (
            select(CardTriggerRow)
            .where(CardTriggerRow.user_id == user_id)
            .order_by(CardTriggerRow.created_at.asc())
        )
        rows = (await self._session.scalars(stmt)).all()
        return [_row_to_trigger(row) for row in rows]

    async def list_user_ids_with_enabled_triggers(self) -> list[str]:
        stmt = select(CardTriggerRow.user_id).where(CardTriggerRow.enabled.is_(True)).distinct()
        return list((await self._session.scalars(stmt)).all())

    async def get_trigger(self, *, user_id: str, trigger_id: str) -> CardTrigger | None:
        stmt = select(CardTriggerRow).where(
            CardTriggerRow.user_id == user_id,
            CardTriggerRow.id == trigger_id,
        )
        row = await self._session.scalar(stmt)
        return _row_to_trigger(row) if row is not None else None

    async def create_trigger(self, trigger: CardTrigger) -> CardTrigger:
        row = CardTriggerRow(
            id=trigger.id,
            user_id=trigger.user_id,
            card_id=trigger.card_id,
            label=trigger.label,
            item_ref=trigger.item_ref,
            trigger_kind=trigger.trigger_kind,
            schedule_json=trigger.schedule.model_dump_json(),
            importance=trigger.importance,
            enabled=trigger.enabled,
            last_fired_at=trigger.last_fired_at,
            created_at=trigger.created_at,
        )
        self._session.add(row)
        await self._session.flush()
        return _row_to_trigger(row)

    async def update_trigger(self, trigger: CardTrigger) -> CardTrigger:
        stmt = select(CardTriggerRow).where(
            CardTriggerRow.user_id == trigger.user_id,
            CardTriggerRow.id == trigger.id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            raise NotFoundError("Trigger not found.")
        row.label = trigger.label
        row.item_ref = trigger.item_ref
        row.trigger_kind = trigger.trigger_kind
        row.schedule_json = trigger.schedule.model_dump_json()
        row.importance = trigger.importance
        row.enabled = trigger.enabled
        row.last_fired_at = trigger.last_fired_at
        await self._session.flush()
        return _row_to_trigger(row)

    async def delete_trigger(self, *, user_id: str, trigger_id: str) -> bool:
        stmt = select(CardTriggerRow).where(
            CardTriggerRow.user_id == user_id,
            CardTriggerRow.id == trigger_id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.flush()
        return True
