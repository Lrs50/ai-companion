import json

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import CompanionActionRow
from ai_companion.adapters.db.repositories.common import ensure_utc
from ai_companion.domain.actions import ActionStatus, ActionType, CompanionAction
from ai_companion.domain.errors import NotFoundError

_JSON_DICT_ADAPTER: TypeAdapter[dict[str, object]] = TypeAdapter(dict[str, object])
_ACTION_TYPE_ADAPTER: TypeAdapter[ActionType] = TypeAdapter(ActionType)
_ACTION_STATUS_ADAPTER: TypeAdapter[ActionStatus] = TypeAdapter(ActionStatus)


def _row_to_action(row: CompanionActionRow) -> CompanionAction:
    return CompanionAction(
        id=row.id,
        user_id=row.user_id,
        thread_id=row.thread_id,
        message_id=row.message_id,
        action_type=_ACTION_TYPE_ADAPTER.validate_python(row.action_type),
        summary=row.summary,
        is_destructive=row.is_destructive,
        status=_ACTION_STATUS_ADAPTER.validate_python(row.status),
        params=_JSON_DICT_ADAPTER.validate_json(row.params_json) if row.params_json else {},
        undo_snapshot=(
            _JSON_DICT_ADAPTER.validate_json(row.undo_snapshot_json)
            if row.undo_snapshot_json
            else {}
        ),
        created_at=ensure_utc(row.created_at),
        resolved_at=ensure_utc(row.resolved_at) if row.resolved_at is not None else None,
    )


class SqlActionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_action(self, action: CompanionAction) -> CompanionAction:
        row = CompanionActionRow(
            id=action.id,
            user_id=action.user_id,
            thread_id=action.thread_id,
            message_id=action.message_id,
            action_type=action.action_type,
            summary=action.summary,
            is_destructive=action.is_destructive,
            status=action.status,
            params_json=json.dumps(action.params),
            undo_snapshot_json=json.dumps(action.undo_snapshot),
            created_at=action.created_at,
            resolved_at=action.resolved_at,
        )
        self._session.add(row)
        await self._session.flush()
        return _row_to_action(row)

    async def get_action(self, *, user_id: str, action_id: str) -> CompanionAction | None:
        stmt = select(CompanionActionRow).where(
            CompanionActionRow.user_id == user_id,
            CompanionActionRow.id == action_id,
        )
        row = await self._session.scalar(stmt)
        return _row_to_action(row) if row is not None else None

    async def list_actions_for_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        limit: int = 50,
    ) -> list[CompanionAction]:
        stmt = (
            select(CompanionActionRow)
            .where(
                CompanionActionRow.user_id == user_id,
                CompanionActionRow.thread_id == thread_id,
            )
            .order_by(CompanionActionRow.created_at.desc())
            .limit(limit)
        )
        rows = list((await self._session.scalars(stmt)).all())
        rows.reverse()
        return [_row_to_action(row) for row in rows]

    async def update_action(self, action: CompanionAction) -> CompanionAction:
        stmt = select(CompanionActionRow).where(
            CompanionActionRow.user_id == action.user_id,
            CompanionActionRow.id == action.id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            raise NotFoundError("Action not found.")
        row.message_id = action.message_id
        row.summary = action.summary
        row.is_destructive = action.is_destructive
        row.status = action.status
        row.params_json = json.dumps(action.params)
        row.undo_snapshot_json = json.dumps(action.undo_snapshot)
        row.resolved_at = action.resolved_at
        await self._session.flush()
        return _row_to_action(row)
