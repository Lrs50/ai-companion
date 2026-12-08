from datetime import datetime

from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.memory import (
    MemoryRepository,
    UpdateMemoryRequest,
    UserMemory,
    normalize_category,
)


class MemoryService:
    def __init__(self, repo: MemoryRepository) -> None:
        self._repo = repo

    async def list_memories(self, user_id: str) -> list[UserMemory]:
        return await self._repo.list_memories(user_id)

    async def upsert_memory(
        self,
        *,
        user_id: str,
        category: str,
        payload: UpdateMemoryRequest,
        now: datetime,
    ) -> UserMemory:
        try:
            normalized = normalize_category(category)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        return await self._repo.upsert_memory(
            user_id=user_id,
            category=normalized,
            content_md=payload.content_md,
            updated_at=now,
        )

    async def delete_memory(self, *, user_id: str, category: str) -> None:
        try:
            normalized = normalize_category(category)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        deleted = await self._repo.delete_memory(user_id=user_id, category=normalized)
        if not deleted:
            raise NotFoundError(f"Memory category '{normalized}' not found.")
