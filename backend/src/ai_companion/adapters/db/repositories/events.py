import json
from datetime import datetime

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import CompanionEventRow
from ai_companion.adapters.db.repositories.common import ensure_utc
from ai_companion.domain.errors import NotFoundError
from ai_companion.domain.heartbeat import CompanionEvent, EventOutcome, NudgeTier

_TIER_ADAPTER: TypeAdapter[NudgeTier] = TypeAdapter(NudgeTier)
_OUTCOME_ADAPTER: TypeAdapter[EventOutcome] = TypeAdapter(EventOutcome)


def _decode_payload(raw: str) -> dict[str, object]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _row_to_event(row: CompanionEventRow) -> CompanionEvent:
    tier: NudgeTier | None = None
    if row.tier is not None:
        tier = _TIER_ADAPTER.validate_python(row.tier)
    outcome: EventOutcome | None = None
    if row.outcome is not None:
        outcome = _OUTCOME_ADAPTER.validate_python(row.outcome)
    return CompanionEvent(
        id=row.id,
        user_id=row.user_id,
        event_type=row.event_type,
        topic=row.topic,
        tier=tier,
        payload=_decode_payload(row.payload_json),
        outcome=outcome,
        created_at=ensure_utc(row.created_at),
    )


class SqlCompanionEventRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_event(self, event: CompanionEvent) -> CompanionEvent:
        row = CompanionEventRow(
            id=event.id,
            user_id=event.user_id,
            event_type=event.event_type,
            topic=event.topic,
            tier=event.tier,
            payload_json=json.dumps(event.payload),
            outcome=event.outcome,
            created_at=event.created_at,
        )
        self._session.add(row)
        await self._session.flush()
        return _row_to_event(row)

    async def get_event(self, *, user_id: str, event_id: str) -> CompanionEvent | None:
        stmt = select(CompanionEventRow).where(
            CompanionEventRow.user_id == user_id,
            CompanionEventRow.id == event_id,
        )
        row = await self._session.scalar(stmt)
        return _row_to_event(row) if row is not None else None

    async def list_recent_events(
        self,
        *,
        user_id: str,
        since: datetime | None = None,
        limit: int = 50,
    ) -> list[CompanionEvent]:
        stmt = select(CompanionEventRow).where(CompanionEventRow.user_id == user_id)
        if since is not None:
            stmt = stmt.where(CompanionEventRow.created_at >= since)
        stmt = stmt.order_by(CompanionEventRow.created_at.desc()).limit(limit)
        rows = (await self._session.scalars(stmt)).all()
        return [_row_to_event(row) for row in rows]

    async def update_event_outcome(
        self,
        *,
        user_id: str,
        event_id: str,
        outcome: EventOutcome,
    ) -> CompanionEvent:
        stmt = select(CompanionEventRow).where(
            CompanionEventRow.user_id == user_id,
            CompanionEventRow.id == event_id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            raise NotFoundError("Companion event not found.")
        row.outcome = outcome
        await self._session.flush()
        return _row_to_event(row)
