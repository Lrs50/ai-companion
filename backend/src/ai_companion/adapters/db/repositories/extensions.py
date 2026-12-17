import json
import uuid
from datetime import UTC, datetime
from typing import Literal, cast

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_companion.adapters.db.models import (
    ExtensionRecordRow,
    UserExtensionRow,
    WorldStateSliceRow,
)
from ai_companion.domain.extensions import (
    ExtensionSyncStatus,
    StoredWorldStateSlice,
    UserExtensionRowData,
    compute_slice_hash,
)
from ai_companion.domain.sdk import ExtensionRecord, RecordInput, WorldStateSlice


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _ensure_utc_required(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _parse_json_dict(raw: str) -> dict[str, object]:
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _to_sync_status(raw: str) -> ExtensionSyncStatus:
    if raw in ("idle", "ok", "error"):
        return cast(Literal["idle", "ok", "error"], raw)
    return "idle"


def _row_to_user_extension(row: UserExtensionRow) -> UserExtensionRowData:
    return UserExtensionRowData(
        user_id=row.user_id,
        extension_id=row.extension_id,
        enabled=row.enabled,
        config_json=_parse_json_dict(row.config_json),
        secrets_encrypted=row.secrets_encrypted,
        oauth_encrypted=row.oauth_encrypted,
        oauth_expires_at=_ensure_utc(row.oauth_expires_at),
        sync_status=_to_sync_status(row.sync_status),
        last_error=row.last_error,
        last_synced_at=_ensure_utc(row.last_synced_at),
        updated_at=_ensure_utc_required(row.updated_at),
    )


def _row_to_record(row: ExtensionRecordRow) -> ExtensionRecord:
    return ExtensionRecord(
        id=row.id,
        user_id=row.user_id,
        extension_id=row.extension_id,
        record_type=row.record_type,
        external_id=row.external_id,
        occurred_at=_ensure_utc_required(row.occurred_at),
        payload=_parse_json_dict(row.payload_json),
        synced_at=_ensure_utc_required(row.synced_at),
    )


def _row_to_slice(row: WorldStateSliceRow) -> StoredWorldStateSlice:
    parsed = _parse_json_dict(row.summary_json)
    summary = str(parsed.get("summary", ""))
    raw_metrics = parsed.get("metrics")
    metrics: dict[str, str | int | float | bool | None] = {}
    if isinstance(raw_metrics, dict):
        for key, value in raw_metrics.items():
            if isinstance(value, (str, int, float, bool)) or value is None:
                metrics[str(key)] = value
    return StoredWorldStateSlice(
        user_id=row.user_id,
        extension_id=row.extension_id,
        summary=summary,
        metrics=metrics,
        content_hash=row.content_hash,
        updated_at=_ensure_utc_required(row.updated_at),
    )


class SqlExtensionRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_user_extension(
        self,
        *,
        user_id: str,
        extension_id: str,
    ) -> UserExtensionRowData | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserExtensionRow).where(
                    UserExtensionRow.user_id == user_id,
                    UserExtensionRow.extension_id == extension_id,
                )
            )
            row = result.scalar_one_or_none()
            return _row_to_user_extension(row) if row is not None else None

    async def list_user_extensions(self, *, user_id: str) -> list[UserExtensionRowData]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserExtensionRow)
                .where(UserExtensionRow.user_id == user_id)
                .order_by(UserExtensionRow.extension_id.asc())
            )
            return [_row_to_user_extension(row) for row in result.scalars().all()]

    async def list_enabled_user_extensions(self) -> list[UserExtensionRowData]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserExtensionRow).where(UserExtensionRow.enabled.is_(True))
            )
            return [_row_to_user_extension(row) for row in result.scalars().all()]

    async def upsert_user_extension(
        self,
        row: UserExtensionRowData,
    ) -> UserExtensionRowData:
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserExtensionRow).where(
                    UserExtensionRow.user_id == row.user_id,
                    UserExtensionRow.extension_id == row.extension_id,
                )
            )
            existing = result.scalar_one_or_none()
            config_str = json.dumps(row.config_json)
            if existing is None:
                db_row = UserExtensionRow(
                    id=str(uuid.uuid4()),
                    user_id=row.user_id,
                    extension_id=row.extension_id,
                    enabled=row.enabled,
                    config_json=config_str,
                    secrets_encrypted=row.secrets_encrypted,
                    oauth_encrypted=row.oauth_encrypted,
                    oauth_expires_at=_ensure_utc(row.oauth_expires_at),
                    sync_status=row.sync_status,
                    last_error=row.last_error,
                    last_synced_at=_ensure_utc(row.last_synced_at),
                    updated_at=_ensure_utc_required(row.updated_at),
                )
                session.add(db_row)
            else:
                existing.enabled = row.enabled
                existing.config_json = config_str
                existing.secrets_encrypted = row.secrets_encrypted
                existing.oauth_encrypted = row.oauth_encrypted
                existing.oauth_expires_at = _ensure_utc(row.oauth_expires_at)
                existing.sync_status = row.sync_status
                existing.last_error = row.last_error
                existing.last_synced_at = _ensure_utc(row.last_synced_at)
                existing.updated_at = _ensure_utc_required(row.updated_at)
                db_row = existing
            await session.commit()
            return _row_to_user_extension(db_row)

    async def upsert_record(
        self,
        *,
        user_id: str,
        extension_id: str,
        record: RecordInput,
        synced_at: datetime,
    ) -> ExtensionRecord:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ExtensionRecordRow).where(
                    ExtensionRecordRow.user_id == user_id,
                    ExtensionRecordRow.extension_id == extension_id,
                    ExtensionRecordRow.external_id == record.external_id,
                )
            )
            existing = result.scalar_one_or_none()
            payload_str = json.dumps(record.payload)
            occurred_utc = _ensure_utc_required(record.occurred_at)
            synced_utc = _ensure_utc_required(synced_at)
            if existing is None:
                db_row = ExtensionRecordRow(
                    id=str(uuid.uuid4()),
                    user_id=user_id,
                    extension_id=extension_id,
                    record_type=record.record_type,
                    external_id=record.external_id,
                    occurred_at=occurred_utc,
                    payload_json=payload_str,
                    synced_at=synced_utc,
                )
                session.add(db_row)
            else:
                existing.record_type = record.record_type
                existing.occurred_at = occurred_utc
                existing.payload_json = payload_str
                existing.synced_at = synced_utc
                db_row = existing
            await session.commit()
            return _row_to_record(db_row)

    async def upsert_records(
        self,
        *,
        user_id: str,
        extension_id: str,
        records: list[RecordInput],
        synced_at: datetime,
    ) -> int:
        if not records:
            return 0
        synced_utc = _ensure_utc_required(synced_at)
        async with self._session_factory() as session:
            external_ids = [r.external_id for r in records]
            existing_result = await session.execute(
                select(ExtensionRecordRow).where(
                    ExtensionRecordRow.user_id == user_id,
                    ExtensionRecordRow.extension_id == extension_id,
                    ExtensionRecordRow.external_id.in_(external_ids),
                )
            )
            existing_map = {row.external_id: row for row in existing_result.scalars().all()}
            for record in records:
                payload_str = json.dumps(record.payload)
                occurred_utc = _ensure_utc_required(record.occurred_at)
                existing = existing_map.get(record.external_id)
                if existing is None:
                    new_row = ExtensionRecordRow(
                        id=str(uuid.uuid4()),
                        user_id=user_id,
                        extension_id=extension_id,
                        record_type=record.record_type,
                        external_id=record.external_id,
                        occurred_at=occurred_utc,
                        payload_json=payload_str,
                        synced_at=synced_utc,
                    )
                    session.add(new_row)
                    existing_map[record.external_id] = new_row
                else:
                    existing.record_type = record.record_type
                    existing.occurred_at = occurred_utc
                    existing.payload_json = payload_str
                    existing.synced_at = synced_utc
            await session.commit()
            return len(records)

    async def replace_records_by_type(
        self,
        *,
        user_id: str,
        extension_id: str,
        record_type: str,
        records: list[RecordInput],
        synced_at: datetime,
    ) -> int:
        synced_utc = _ensure_utc_required(synced_at)
        keep_ids = {r.external_id for r in records}
        async with self._session_factory() as session:
            delete_stmt = delete(ExtensionRecordRow).where(
                ExtensionRecordRow.user_id == user_id,
                ExtensionRecordRow.extension_id == extension_id,
                ExtensionRecordRow.record_type == record_type,
            )
            if keep_ids:
                delete_stmt = delete_stmt.where(ExtensionRecordRow.external_id.notin_(keep_ids))
            await session.execute(delete_stmt)

            if records:
                existing_result = await session.execute(
                    select(ExtensionRecordRow).where(
                        ExtensionRecordRow.user_id == user_id,
                        ExtensionRecordRow.extension_id == extension_id,
                        ExtensionRecordRow.external_id.in_(keep_ids),
                    )
                )
                existing_map = {row.external_id: row for row in existing_result.scalars().all()}
                for record in records:
                    payload_str = json.dumps(record.payload)
                    occurred_utc = _ensure_utc_required(record.occurred_at)
                    existing = existing_map.get(record.external_id)
                    if existing is None:
                        new_row = ExtensionRecordRow(
                            id=str(uuid.uuid4()),
                            user_id=user_id,
                            extension_id=extension_id,
                            record_type=record_type,
                            external_id=record.external_id,
                            occurred_at=occurred_utc,
                            payload_json=payload_str,
                            synced_at=synced_utc,
                        )
                        session.add(new_row)
                        existing_map[record.external_id] = new_row
                    else:
                        existing.record_type = record_type
                        existing.occurred_at = occurred_utc
                        existing.payload_json = payload_str
                        existing.synced_at = synced_utc
            await session.commit()
            return len(records)

    async def delete_record(
        self,
        *,
        user_id: str,
        extension_id: str,
        external_id: str,
    ) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                delete(ExtensionRecordRow).where(
                    ExtensionRecordRow.user_id == user_id,
                    ExtensionRecordRow.extension_id == extension_id,
                    ExtensionRecordRow.external_id == external_id,
                )
            )
            await session.commit()
            return bool(getattr(result, "rowcount", 0))

    async def query_records(
        self,
        *,
        user_id: str,
        extension_id: str,
        record_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 50,
        order: Literal["asc", "desc"] = "asc",
    ) -> list[ExtensionRecord]:
        clamped_limit = max(1, min(limit, 500))
        stmt = select(ExtensionRecordRow).where(
            ExtensionRecordRow.user_id == user_id,
            ExtensionRecordRow.extension_id == extension_id,
        )
        if record_type is not None:
            stmt = stmt.where(ExtensionRecordRow.record_type == record_type)
        if since is not None:
            stmt = stmt.where(ExtensionRecordRow.occurred_at >= _ensure_utc_required(since))
        if until is not None:
            stmt = stmt.where(ExtensionRecordRow.occurred_at <= _ensure_utc_required(until))
        order_col = (
            ExtensionRecordRow.occurred_at.desc()
            if order == "desc"
            else ExtensionRecordRow.occurred_at.asc()
        )
        stmt = stmt.order_by(order_col).limit(clamped_limit)

        async with self._session_factory() as session:
            result = await session.execute(stmt)
            return [_row_to_record(row) for row in result.scalars().all()]

    async def upsert_world_state_slice(
        self,
        *,
        user_id: str,
        extension_id: str,
        slice_data: WorldStateSlice,
        updated_at: datetime,
    ) -> StoredWorldStateSlice:
        content_hash = compute_slice_hash(slice_data)
        summary_str = json.dumps({"summary": slice_data.summary, "metrics": slice_data.metrics})
        updated_utc = _ensure_utc_required(updated_at)

        async with self._session_factory() as session:
            result = await session.execute(
                select(WorldStateSliceRow).where(
                    WorldStateSliceRow.user_id == user_id,
                    WorldStateSliceRow.extension_id == extension_id,
                )
            )
            existing = result.scalar_one_or_none()
            if existing is None:
                db_row = WorldStateSliceRow(
                    id=str(uuid.uuid4()),
                    user_id=user_id,
                    extension_id=extension_id,
                    summary_json=summary_str,
                    content_hash=content_hash,
                    updated_at=updated_utc,
                )
                session.add(db_row)
                await session.commit()
                return _row_to_slice(db_row)
            if existing.content_hash == content_hash:
                return _row_to_slice(existing)
            existing.summary_json = summary_str
            existing.content_hash = content_hash
            existing.updated_at = updated_utc
            await session.commit()
            return _row_to_slice(existing)

    async def list_world_state_slices(
        self,
        *,
        user_id: str,
    ) -> list[StoredWorldStateSlice]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorldStateSliceRow)
                .where(WorldStateSliceRow.user_id == user_id)
                .order_by(WorldStateSliceRow.extension_id.asc())
            )
            return [_row_to_slice(row) for row in result.scalars().all()]
