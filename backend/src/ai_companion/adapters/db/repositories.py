import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import (
    ChatMessageRow,
    DashboardCardRow,
    DashboardSpaceRow,
    SessionRow,
    UserMemoryRow,
    UserRow,
)
from ai_companion.domain.auth import User, UserSession, UserWithPassword
from ai_companion.domain.chat import ChatMessage, ChatRole
from ai_companion.domain.dashboard import CardConfig, CardLayoutItem, DashboardCard, DashboardSpace
from ai_companion.domain.errors import ConflictError
from ai_companion.domain.memory import UserMemory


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


def _row_to_chat_message(row: ChatMessageRow) -> ChatMessage:
    role: ChatRole = "assistant" if row.role == "assistant" else "user"
    return ChatMessage(
        id=row.id,
        user_id=row.user_id,
        role=role,
        content=row.content,
        created_at=_ensure_utc(row.created_at),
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


class SqlChatRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_messages(self, *, user_id: str, limit: int = 50) -> list[ChatMessage]:
        stmt = (
            select(ChatMessageRow)
            .where(ChatMessageRow.user_id == user_id)
            .order_by(ChatMessageRow.created_at.desc())
            .limit(limit)
        )
        rows = list((await self._session.scalars(stmt)).all())
        rows.reverse()
        return [_row_to_chat_message(row) for row in rows]

    async def create_message(self, message: ChatMessage) -> ChatMessage:
        row = ChatMessageRow(
            id=message.id,
            user_id=message.user_id,
            role=message.role,
            content=message.content,
            tool_calls_json=None,
            created_at=message.created_at,
        )
        self._session.add(row)
        await self._session.flush()
        return _row_to_chat_message(row)
