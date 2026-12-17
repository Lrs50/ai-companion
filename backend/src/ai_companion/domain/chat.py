from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from ai_companion.domain.actions import CompanionActionPublic
from ai_companion.domain.agent import ImageAttachment

ChatRole = Literal["user", "assistant"]


class ChatAttachmentMeta(BaseModel):
    name: str
    mime_type: str


class ChatMessage(BaseModel):
    id: str
    user_id: str
    thread_id: str | None = None
    role: ChatRole
    content: str
    attachments: list[ChatAttachmentMeta] = Field(default_factory=list)
    tool_badges: list[str] = Field(default_factory=list)
    actions: list[CompanionActionPublic] = Field(default_factory=list)
    created_at: datetime


class ChatThread(BaseModel):
    id: str
    user_id: str
    title: str
    is_default_quick_chat: bool = False
    created_at: datetime
    updated_at: datetime


class CreateThreadRequest(BaseModel):
    title: str = Field(default="New Talk", min_length=1, max_length=120)


class RenameThreadRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class SendChatRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    images: list[ImageAttachment] = Field(default_factory=list)
    web_search: bool = True
    surface: Literal["speech_box", "chat_page"] = "speech_box"
    think_deeper: bool = False


class ChatTurnResponse(BaseModel):
    thread_id: str
    user_message: ChatMessage
    assistant_message: ChatMessage
    actions: list[CompanionActionPublic] = Field(default_factory=list)
    suggest_full_chat: bool = False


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
    async def list_threads(self, *, user_id: str) -> list[ChatThread]: ...
    async def get_thread(self, *, user_id: str, thread_id: str) -> ChatThread | None: ...
    async def get_or_create_quick_chat_thread(
        self,
        *,
        user_id: str,
        now: datetime,
    ) -> ChatThread: ...
    async def demote_quick_chat_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        title: str | None,
        updated_at: datetime,
    ) -> None: ...
    async def create_thread(self, thread: ChatThread) -> ChatThread: ...
    async def rename_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        title: str,
        updated_at: datetime,
    ) -> ChatThread | None: ...
    async def touch_thread(
        self,
        *,
        user_id: str,
        thread_id: str,
        updated_at: datetime,
    ) -> None: ...
    async def delete_thread(self, *, user_id: str, thread_id: str) -> bool: ...
    async def list_messages(
        self,
        *,
        user_id: str,
        thread_id: str | None = None,
        limit: int = 50,
    ) -> list[ChatMessage]: ...
    async def create_message(self, message: ChatMessage) -> ChatMessage: ...
