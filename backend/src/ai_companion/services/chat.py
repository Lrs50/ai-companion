import uuid
from datetime import datetime, timedelta

from ai_companion.domain.auth import User
from ai_companion.domain.chat import (
    ChatMessage,
    ChatRepository,
    ChatTurnResponse,
    SendChatRequest,
    build_stub_companion_reply,
)
from ai_companion.domain.errors import ValidationError


class ChatService:
    def __init__(self, repo: ChatRepository) -> None:
        self._repo = repo

    async def list_messages(self, *, user_id: str, limit: int = 50) -> list[ChatMessage]:
        return await self._repo.list_messages(user_id=user_id, limit=limit)

    async def send_message(
        self,
        *,
        user: User,
        payload: SendChatRequest,
        now: datetime,
    ) -> ChatTurnResponse:
        content = payload.content.strip()
        if not content:
            raise ValidationError("Message cannot be empty.")

        user_msg = await self._repo.create_message(
            ChatMessage(
                id=str(uuid.uuid4()),
                user_id=user.id,
                role="user",
                content=content,
                created_at=now,
            )
        )
        reply_text = build_stub_companion_reply(
            user_message=content,
            display_name=user.display_name,
            now=now,
        )
        assistant_msg = await self._repo.create_message(
            ChatMessage(
                id=str(uuid.uuid4()),
                user_id=user.id,
                role="assistant",
                content=reply_text,
                created_at=now + timedelta(milliseconds=1),
            )
        )
        return ChatTurnResponse(
            user_message=user_msg,
            assistant_message=assistant_msg,
        )
