from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from ai_companion.domain.auth import User
from ai_companion.domain.dashboard import (
    BatchLayoutRequest,
    CreateCardRequest,
    CreateSpaceRequest,
    DashboardCard,
    DashboardSpace,
    UpdateCardRequest,
    UpdateSpaceRequest,
)
from ai_companion.entrypoints.deps import get_current_user, get_dashboard_service
from ai_companion.services.dashboard import DashboardService

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/spaces", response_model=list[DashboardSpace])
async def list_spaces(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DashboardService, Depends(get_dashboard_service)],
) -> list[DashboardSpace]:
    return await service.list_spaces(current_user.id)


@router.post("/spaces", response_model=DashboardSpace, status_code=status.HTTP_201_CREATED)
async def create_space(
    payload: CreateSpaceRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DashboardService, Depends(get_dashboard_service)],
) -> DashboardSpace:
    return await service.create_space(
        user_id=current_user.id,
        payload=payload,
        now=datetime.now(UTC),
    )


@router.patch("/spaces/{space_id}", response_model=DashboardSpace)
async def rename_space(
    space_id: str,
    payload: UpdateSpaceRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DashboardService, Depends(get_dashboard_service)],
) -> DashboardSpace:
    return await service.rename_space(
        user_id=current_user.id,
        space_id=space_id,
        payload=payload,
    )


@router.delete("/spaces/{space_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_space(
    space_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DashboardService, Depends(get_dashboard_service)],
) -> Response:
    await service.delete_space(user_id=current_user.id, space_id=space_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/spaces/{space_id}/cards", response_model=list[DashboardCard])
async def list_cards(
    space_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DashboardService, Depends(get_dashboard_service)],
) -> list[DashboardCard]:
    return await service.list_cards(user_id=current_user.id, space_id=space_id)


@router.post(
    "/spaces/{space_id}/cards",
    response_model=DashboardCard,
    status_code=status.HTTP_201_CREATED,
)
async def create_card(
    space_id: str,
    payload: CreateCardRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DashboardService, Depends(get_dashboard_service)],
) -> DashboardCard:
    return await service.create_card(
        user_id=current_user.id,
        space_id=space_id,
        payload=payload,
        now=datetime.now(UTC),
    )


@router.patch("/cards/{card_id}", response_model=DashboardCard)
async def update_card(
    card_id: str,
    payload: UpdateCardRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DashboardService, Depends(get_dashboard_service)],
) -> DashboardCard:
    return await service.update_card(
        user_id=current_user.id,
        card_id=card_id,
        payload=payload,
        now=datetime.now(UTC),
    )


@router.delete("/cards/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_card(
    card_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DashboardService, Depends(get_dashboard_service)],
) -> Response:
    await service.delete_card(user_id=current_user.id, card_id=card_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/spaces/{space_id}/layout", response_model=list[DashboardCard])
async def update_layout(
    space_id: str,
    payload: BatchLayoutRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DashboardService, Depends(get_dashboard_service)],
) -> list[DashboardCard]:
    return await service.update_layout(
        user_id=current_user.id,
        space_id=space_id,
        payload=payload,
        now=datetime.now(UTC),
    )
