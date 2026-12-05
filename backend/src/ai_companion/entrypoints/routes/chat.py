from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from ai_companion.domain.auth import User
from ai_companion.domain.chat import ChatMessage, ChatTurnResponse, SendChatRequest
from ai_companion.entrypoints.deps import get_chat_service, get_current_user
from ai_companion.services.chat import ChatService

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.get("/messages", response_model=list[ChatMessage])
async def list_messages(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ChatMessage]:
    return await service.list_messages(user_id=current_user.id, limit=limit)


@router.post("/messages", response_model=ChatTurnResponse, status_code=status.HTTP_201_CREATED)
async def send_message(
    payload: SendChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatTurnResponse:
    return await service.send_message(
        user=current_user,
        payload=payload,
        now=datetime.now(UTC),
    )
