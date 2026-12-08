from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from ai_companion.domain.auth import User
from ai_companion.domain.triggers import CardTrigger, CreateTriggerRequest, UpdateTriggerRequest
from ai_companion.entrypoints.deps import get_current_user, get_trigger_service
from ai_companion.services.triggers import TriggerService

router = APIRouter(prefix="/api", tags=["triggers"])


@router.get("/cards/{card_id}/triggers", response_model=list[CardTrigger])
async def list_card_triggers(
    card_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[TriggerService, Depends(get_trigger_service)],
) -> list[CardTrigger]:
    return await service.list_triggers_for_card(user_id=current_user.id, card_id=card_id)


@router.post(
    "/cards/{card_id}/triggers",
    response_model=CardTrigger,
    status_code=status.HTTP_201_CREATED,
)
async def create_card_trigger(
    card_id: str,
    payload: CreateTriggerRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[TriggerService, Depends(get_trigger_service)],
) -> CardTrigger:
    return await service.create_trigger(
        user_id=current_user.id,
        card_id=card_id,
        payload=payload,
        now=datetime.now(UTC),
    )


@router.get("/triggers", response_model=list[CardTrigger])
async def list_triggers(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[TriggerService, Depends(get_trigger_service)],
) -> list[CardTrigger]:
    return await service.list_triggers_for_user(user_id=current_user.id)


@router.patch("/triggers/{trigger_id}", response_model=CardTrigger)
async def update_trigger(
    trigger_id: str,
    payload: UpdateTriggerRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[TriggerService, Depends(get_trigger_service)],
) -> CardTrigger:
    return await service.update_trigger(
        user_id=current_user.id,
        trigger_id=trigger_id,
        payload=payload,
    )


@router.delete("/triggers/{trigger_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_trigger(
    trigger_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[TriggerService, Depends(get_trigger_service)],
) -> Response:
    await service.delete_trigger(user_id=current_user.id, trigger_id=trigger_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
