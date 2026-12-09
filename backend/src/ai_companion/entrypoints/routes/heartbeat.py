from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from ai_companion.domain.auth import User
from ai_companion.domain.heartbeat import HeartbeatRunRequest, HeartbeatRunResult
from ai_companion.entrypoints.deps import get_current_user, get_heartbeat_service
from ai_companion.services.heartbeat import HeartbeatService

router = APIRouter(prefix="/api/heartbeat", tags=["heartbeat"])


@router.post("/run", response_model=HeartbeatRunResult)
async def run_heartbeat(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[HeartbeatService, Depends(get_heartbeat_service)],
    payload: HeartbeatRunRequest | None = None,
) -> HeartbeatRunResult:
    force = payload.force if payload is not None else False
    return await service.run_for_user(
        user_id=current_user.id,
        now=datetime.now(UTC),
        force=force,
    )
