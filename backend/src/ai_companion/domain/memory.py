from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, Field


class UserMemory(BaseModel):
    user_id: str
    category: str
    content_md: str
    updated_at: datetime


class UpdateMemoryRequest(BaseModel):
    content_md: str = Field(max_length=16000)


def normalize_category(raw_category: str) -> str:
    cleaned = raw_category.strip().lower().replace(" ", "_")
    if not cleaned or len(cleaned) > 64:
        raise ValueError("Category must be between 1 and 64 characters.")
    if not all(ch.isalnum() or ch in {"_", "-"} for ch in cleaned):
        raise ValueError("Category may only contain letters, numbers, '-' and '_'.")
    return cleaned


class MemoryRepository(Protocol):
    async def list_memories(self, user_id: str) -> list[UserMemory]: ...
    async def get_memory(self, *, user_id: str, category: str) -> UserMemory | None: ...
    async def upsert_memory(
        self,
        *,
        user_id: str,
        category: str,
        content_md: str,
        updated_at: datetime,
    ) -> UserMemory: ...
    async def delete_memory(self, *, user_id: str, category: str) -> bool: ...
