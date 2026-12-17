import json
import uuid
from datetime import datetime

from pydantic import TypeAdapter
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ai_companion.adapters.db.models import ChatMessageRow, ChatThreadRow
from ai_companion.adapters.db.repositories.common import ensure_utc
from ai_companion.domain.chat import ChatAttachmentMeta, ChatMessage, ChatRole, ChatThread

_ATTACHMENTS_ADAPTER: TypeAdapter[list[ChatAttachmentMeta]] = TypeAdapter(list[ChatAttachmentMeta])
_STRING_LIST_ADAPTER: TypeAdapter[list[str]] = TypeAdapter(list[str])


def _row_to_chat_thread(row: ChatThreadRow) -> ChatThread:
    return ChatThread(
        id=row.id,
        user_id=row.user_id,
        title=row.title,
        is_default_quick_chat=row.is_default_quick_chat,
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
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
        created_at=ensure_utc(row.created_at),
    )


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
            await self._session.commit()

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

    async def demote_quick_chat_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        title: str | None,
        updated_at: datetime,
    ) -> None:
        values: dict[str, object] = {
            "is_default_quick_chat": False,
            "updated_at": updated_at,
        }
        if title is not None:
            values["title"] = title
        await self._session.execute(
            update(ChatThreadRow)
            .where(
                ChatThreadRow.user_id == user_id,
                ChatThreadRow.id == thread_id,
            )
            .values(**values)
        )
        await self._session.flush()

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
        await self._session.commit()
        return _row_to_chat_message(row)
