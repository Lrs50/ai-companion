from collections.abc import AsyncIterator
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from ai_companion.domain.companion import CompanionMood, ThinkingEffort


class ImageAttachment(BaseModel):
    name: str = Field(default="image.png", max_length=120)
    mime_type: Literal["image/png", "image/jpeg", "image/webp", "image/gif"]
    data_base64: str = Field(min_length=4)


class ToolSchema(BaseModel):
    name: str
    label: str
    description: str
    parameters: dict[str, object]


AgentEventType = Literal[
    "thinking_start",
    "thinking_end",
    "token",
    "tool_start",
    "tool_end",
    "companion_signal",
    "done",
    "error",
]


class AgentEvent(BaseModel):
    type: AgentEventType
    text: str = ""
    tool_name: str | None = None
    tool_label: str | None = None
    mood: CompanionMood | None = None
    perch: str | None = None
    error: str | None = None


class ToolExecutionResult(BaseModel):
    ok: bool
    summary: str
    data: dict[str, object] = Field(default_factory=dict)


class ToolExecutor(Protocol):
    async def execute_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult: ...


class AgentHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AgentTurnRequest(BaseModel):
    user_id: str
    thread_id: str
    model: str
    system_prompt: str
    history: list[AgentHistoryItem] = Field(default_factory=list)
    user_message: str
    images: list[ImageAttachment] = Field(default_factory=list)
    web_search_enabled: bool = True
    thinking_level: ThinkingEffort = "off"
    tools: list[ToolSchema] = Field(default_factory=list)


class AgentRunner(Protocol):
    def stream_turn(
        self,
        request: AgentTurnRequest,
        tool_executor: ToolExecutor,
    ) -> AsyncIterator[AgentEvent]: ...
    async def prewarm(
        self,
        *,
        user_id: str,
        model: str,
        tools: list[ToolSchema],
    ) -> None: ...
    async def abort_turn(self, *, user_id: str) -> bool: ...
    async def shutdown(self) -> None: ...


class WebSearchResult(BaseModel):
    answer: str
    sources: list[str] = Field(default_factory=list)


class WebSearcher(Protocol):
    async def search(self, *, query: str) -> WebSearchResult: ...
