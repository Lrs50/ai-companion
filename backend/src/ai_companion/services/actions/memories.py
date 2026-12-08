from datetime import datetime

from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.memory import MemoryRepository, UserMemory
from ai_companion.services.actions.parsing import normalize_memory_category, require_str


async def stage_clear_memory(
    *,
    memory_repo: MemoryRepository,
    user_id: str,
    params: dict[str, object],
) -> tuple[str, dict[str, object]]:
    category = normalize_memory_category(require_str(params, "category"))
    existing = await memory_repo.get_memory(user_id=user_id, category=category)
    if existing is None:
        raise NotFoundError(f"Memory category '{category}' not found.")
    return f'Clear memory category "{category}"?', {"category": category}


async def apply_clear_memory(
    *,
    memory_repo: MemoryRepository,
    user_id: str,
    params: dict[str, object],
) -> tuple[str, dict[str, object]]:
    category = normalize_memory_category(require_str(params, "category"))
    existing = await memory_repo.get_memory(user_id=user_id, category=category)
    if existing is None:
        raise NotFoundError(f"Memory category '{category}' not found.")
    undo_snapshot: dict[str, object] = {"memory": existing.model_dump(mode="json")}
    await memory_repo.delete_memory(user_id=user_id, category=category)
    return f'Cleared memory "{category}"', undo_snapshot


async def apply_upsert_memory(
    *,
    memory_repo: MemoryRepository,
    user_id: str,
    params: dict[str, object],
    now: datetime,
) -> tuple[str, dict[str, object], dict[str, object]]:
    category = normalize_memory_category(require_str(params, "category"))
    raw_content = params.get("content_md") if "content_md" in params else params.get("content")
    if not isinstance(raw_content, str):
        raise ValidationError("Parameter 'content_md' must be a string.")
    if len(raw_content) > 16000:
        raise ValidationError("Memory content cannot exceed 16000 characters.")
    existing_mem = await memory_repo.get_memory(user_id=user_id, category=category)
    undo_snapshot: dict[str, object] = {
        "category": category,
        "previous": existing_mem.model_dump(mode="json") if existing_mem else None,
    }
    await memory_repo.upsert_memory(
        user_id=user_id,
        category=category,
        content_md=raw_content,
        updated_at=now,
    )
    verb = "Updated" if existing_mem is not None else "Saved"
    return (
        f'{verb} memory "{category}"',
        {"category": category},
        undo_snapshot,
    )


async def revert_upsert_memory(
    *,
    memory_repo: MemoryRepository,
    user_id: str,
    snapshot: dict[str, object],
) -> None:
    category = normalize_memory_category(require_str(snapshot, "category"))
    prev_raw = snapshot.get("previous")
    if prev_raw is None:
        await memory_repo.delete_memory(user_id=user_id, category=category)
    else:
        prev_mem = UserMemory.model_validate(prev_raw)
        await memory_repo.upsert_memory(
            user_id=user_id,
            category=prev_mem.category,
            content_md=prev_mem.content_md,
            updated_at=prev_mem.updated_at,
        )


async def revert_clear_memory(
    *,
    memory_repo: MemoryRepository,
    user_id: str,
    snapshot: dict[str, object],
) -> None:
    prev_mem = UserMemory.model_validate(snapshot.get("memory"))
    await memory_repo.upsert_memory(
        user_id=user_id,
        category=prev_mem.category,
        content_md=prev_mem.content_md,
        updated_at=prev_mem.updated_at,
    )
