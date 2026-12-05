from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

ChatRole = Literal["user", "assistant"]


class ChatMessage(BaseModel):
    id: str
    user_id: str
    role: ChatRole
    content: str
    created_at: datetime


class SendChatRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class ChatTurnResponse(BaseModel):
    user_message: ChatMessage
    assistant_message: ChatMessage


def build_stub_companion_reply(
    *,
    user_message: str,
    display_name: str,
    now: datetime,
) -> str:
    lowered = user_message.strip().lower()
    hour = now.hour
    if "hello" in lowered or "hi" in lowered or "hey" in lowered:
        greeting = (
            "Good evening" if hour >= 18 else "Good afternoon" if hour >= 12 else "Good morning"
        )
        return f"{greeting}, {display_name}. I'm up on the sill."
    if "time" in lowered or "sky" in lowered:
        return "The window follows your local clock. You can change the time of day in Settings."
    if "memory" in lowered or "remember" in lowered:
        return "Anything you write in a memory card stays saved to your account."
    return (
        f"Saved that, {display_name}. Live chat replies are not wired up yet, "
        "so I'm just listening for now."
    )


class ChatRepository(Protocol):
    async def list_messages(self, *, user_id: str, limit: int = 50) -> list[ChatMessage]: ...
    async def create_message(self, message: ChatMessage) -> ChatMessage: ...
