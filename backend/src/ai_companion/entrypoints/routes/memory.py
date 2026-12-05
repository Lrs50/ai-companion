from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from ai_companion.domain.auth import User
from ai_companion.domain.memory import UpdateMemoryRequest, UserMemory
from ai_companion.entrypoints.deps import get_current_user, get_memory_service
from ai_companion.services.memory import MemoryService

router = APIRouter(prefix="/api/memories", tags=["memories"])


@router.get("", response_model=list[UserMemory])
async def list_memories(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> list[UserMemory]:
    return await service.list_memories(current_user.id)


@router.put("/{category}", response_model=UserMemory)
async def upsert_memory(
    category: str,
    payload: UpdateMemoryRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> UserMemory:
    return await service.upsert_memory(
        user_id=current_user.id,
        category=category,
        payload=payload,
        now=datetime.now(UTC),
    )
