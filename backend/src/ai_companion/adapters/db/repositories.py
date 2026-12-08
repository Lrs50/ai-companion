import json
import uuid
from datetime import UTC, datetime

from pydantic import TypeAdapter
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import (
    CardTriggerRow,
    ChatMessageRow,
    ChatThreadRow,
    CompanionActionRow,
    DashboardCardRow,
    DashboardSpaceRow,
    SessionRow,
    UserMemoryRow,
    UserPreferencesRow,
    UserRow,
)
from ai_companion.domain.actions import ActionStatus, ActionType, CompanionAction
from ai_companion.domain.auth import User, UserSession, UserWithPassword
from ai_companion.domain.chat import ChatAttachmentMeta, ChatMessage, ChatRole, ChatThread
from ai_companion.domain.dashboard import CardConfig, CardLayoutItem, DashboardCard, DashboardSpace
from ai_companion.domain.errors import ConflictError, NotFoundError
from ai_companion.domain.memory import UserMemory
from ai_companion.domain.preferences import UserPreferences
from ai_companion.domain.triggers import (
    CardTrigger,
    TriggerImportance,
    TriggerKind,
    TriggerSchedule,
)

_ATTACHMENTS_ADAPTER: TypeAdapter[list[ChatAttachmentMeta]] = TypeAdapter(list[ChatAttachmentMeta])
_STRING_LIST_ADAPTER: TypeAdapter[list[str]] = TypeAdapter(list[str])
_JSON_DICT_ADAPTER: TypeAdapter[dict[str, object]] = TypeAdapter(dict[str, object])
_ACTION_TYPE_ADAPTER: TypeAdapter[ActionType] = TypeAdapter(ActionType)
_ACTION_STATUS_ADAPTER: TypeAdapter[ActionStatus] = TypeAdapter(ActionStatus)
_TRIGGER_KIND_ADAPTER: TypeAdapter[TriggerKind] = TypeAdapter(TriggerKind)
_TRIGGER_IMPORTANCE_ADAPTER: TypeAdapter[TriggerImportance] = TypeAdapter(TriggerImportance)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _row_to_user(row: UserRow) -> User:
    return User(
        id=row.id,
        email=row.email,
        display_name=row.display_name,
        created_at=_ensure_utc(row.created_at),
    )


def _row_to_space(row: DashboardSpaceRow) -> DashboardSpace:
    return DashboardSpace(
        id=row.id,
        user_id=row.user_id,
        name=row.name,
        position=row.position,
        created_at=_ensure_utc(row.created_at),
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
        created_at=_ensure_utc(row.created_at),
        updated_at=_ensure_utc(row.updated_at),
    )


def _row_to_memory(row: UserMemoryRow) -> UserMemory:
    return UserMemory(
        user_id=row.user_id,
        category=row.category,
        content_md=row.content_md,
        updated_at=_ensure_utc(row.updated_at),
    )


def _row_to_chat_thread(row: ChatThreadRow) -> ChatThread:
    return ChatThread(
        id=row.id,
        user_id=row.user_id,
        title=row.title,
        is_default_quick_chat=row.is_default_quick_chat,
        created_at=_ensure_utc(row.created_at),
        updated_at=_ensure_utc(row.updated_at),
    )


def _row_to_chat_message(row: ChatMessageRow) -> ChatMessage:
    role: ChatRole = "assistant" if row.role == "assistant" else "user"
    attachments = (
        _ATTACHMENTS_ADAPTER.validate_json(row.attachments_json) if row.attachments_json else []
    )
    tool_badges = (
        _STRING_LIST_ADAPTER.validate_json(row.tool_badges_json) if row.tool_badges_json else []
    )
    return ChatMessage(
        id=row.id,
        user_id=row.user_id,
        thread_id=row.thread_id,
        role=role,
        content=row.content,
        attachments=attachments,
        tool_badges=tool_badges,
        created_at=_ensure_utc(row.created_at),
    )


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
        created_at=_ensure_utc(row.created_at),
        resolved_at=_ensure_utc(row.resolved_at) if row.resolved_at is not None else None,
    )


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
        last_fired_at=_ensure_utc(row.last_fired_at) if row.last_fired_at is not None else None,
        created_at=_ensure_utc(row.created_at),
    )


def _row_to_preferences(row: UserPreferencesRow) -> UserPreferences:
    return UserPreferences(
        user_id=row.user_id,
        active_companion_id=row.active_companion_id,
        quiet_hours_start=row.quiet_hours_start,
        quiet_hours_end=row.quiet_hours_end,
        chat_model=row.chat_model,
        heartbeat_model=row.heartbeat_model,
        updated_at=_ensure_utc(row.updated_at),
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
            created_at=_ensure_utc(row.created_at),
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
        if _ensure_utc(session_row.expires_at) <= _ensure_utc(now):
            await self._session.execute(
                delete(SessionRow).where(SessionRow.token_hash == token_hash)
            )
            await self._session.flush()
            return None
        return _row_to_user(user_row)

    async def delete_session(self, token_hash: str) -> None:
        await self._session.execute(delete(SessionRow).where(SessionRow.token_hash == token_hash))
        await self._session.flush()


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


class SqlChatRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_threads(self, *, user_id: str) -> list[ChatThread]:
        stmt = (
            select(ChatThreadRow)
            .where(ChatThreadRow.user_id == user_id)
            .order_by(ChatThreadRow.is_default_quick_chat.desc(), ChatThreadRow.updated_at.desc())
        )
        rows = (await self._session.scalars(stmt)).all()
        return [_row_to_chat_thread(row) for row in rows]

    async def get_thread(self, *, user_id: str, thread_id: str) -> ChatThread | None:
        stmt = select(ChatThreadRow).where(
            ChatThreadRow.user_id == user_id,
            ChatThreadRow.id == thread_id,
        )
        row = await self._session.scalar(stmt)
        return _row_to_chat_thread(row) if row is not None else None

    async def get_or_create_quick_chat_thread(
        self,
        *,
        user_id: str,
        now: datetime,
    ) -> ChatThread:
        stmt = select(ChatThreadRow).where(
            ChatThreadRow.user_id == user_id,
            ChatThreadRow.is_default_quick_chat.is_(True),
        )
        row = await self._session.scalar(stmt)
        if row is None:
            row = ChatThreadRow(
                id=str(uuid.uuid4()),
                user_id=user_id,
                title="Quick Chat",
                is_default_quick_chat=True,
                created_at=now,
                updated_at=now,
            )
            self._session.add(row)
            await self._session.flush()

        await self._session.execute(
            update(ChatMessageRow)
            .where(
                ChatMessageRow.user_id == user_id,
                ChatMessageRow.thread_id.is_(None),
            )
            .values(thread_id=row.id)
        )
        await self._session.flush()
        return _row_to_chat_thread(row)

    async def create_thread(self, thread: ChatThread) -> ChatThread:
        row = ChatThreadRow(
            id=thread.id,
            user_id=thread.user_id,
            title=thread.title,
            is_default_quick_chat=thread.is_default_quick_chat,
            created_at=thread.created_at,
            updated_at=thread.updated_at,
        )
        self._session.add(row)
        await self._session.flush()
        return _row_to_chat_thread(row)

    async def rename_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        title: str,
        updated_at: datetime,
    ) -> ChatThread | None:
        stmt = select(ChatThreadRow).where(
            ChatThreadRow.user_id == user_id,
            ChatThreadRow.id == thread_id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            return None
        row.title = title
        row.updated_at = updated_at
        await self._session.flush()
        return _row_to_chat_thread(row)

    async def touch_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        updated_at: datetime,
    ) -> None:
        await self._session.execute(
            update(ChatThreadRow)
            .where(
                ChatThreadRow.user_id == user_id,
                ChatThreadRow.id == thread_id,
            )
            .values(updated_at=updated_at)
        )
        await self._session.flush()

    async def delete_thread(self, *, user_id: str, thread_id: str) -> bool:
        stmt = select(ChatThreadRow).where(
            ChatThreadRow.user_id == user_id,
            ChatThreadRow.id == thread_id,
        )
        row = await self._session.scalar(stmt)
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.flush()
        return True

    async def list_messages(
        self,
        *,
        user_id: str,
        thread_id: str | None = None,
        limit: int = 50,
    ) -> list[ChatMessage]:
        stmt = select(ChatMessageRow).where(ChatMessageRow.user_id == user_id)
        if thread_id is not None:
            stmt = stmt.where(ChatMessageRow.thread_id == thread_id)
        stmt = stmt.order_by(ChatMessageRow.created_at.desc()).limit(limit)
        rows = list((await self._session.scalars(stmt)).all())
        rows.reverse()
        return [_row_to_chat_message(row) for row in rows]

    async def create_message(self, message: ChatMessage) -> ChatMessage:
        attachments_json = (
            json.dumps([item.model_dump(mode="json") for item in message.attachments])
            if message.attachments
            else None
        )
        tool_badges_json = json.dumps(message.tool_badges) if message.tool_badges else None
        row = ChatMessageRow(
            id=message.id,
            user_id=message.user_id,
            thread_id=message.thread_id,
            role=message.role,
            content=message.content,
            tool_calls_json=None,
            attachments_json=attachments_json,
            tool_badges_json=tool_badges_json,
            created_at=message.created_at,
        )
        self._session.add(row)
        await self._session.flush()
        return _row_to_chat_message(row)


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
