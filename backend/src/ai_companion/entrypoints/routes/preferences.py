from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from ai_companion.domain.auth import User
from ai_companion.domain.preferences import UpdatePreferencesRequest, UserPreferences
from ai_companion.entrypoints.deps import get_current_user, get_preferences_service
from ai_companion.services.preferences import PreferencesService

router = APIRouter(prefix="/api/preferences", tags=["preferences"])


@router.get("", response_model=UserPreferences)
async def get_preferences(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[PreferencesService, Depends(get_preferences_service)],
) -> UserPreferences:
    return await service.get_preferences(user_id=current_user.id, now=datetime.now(UTC))


@router.patch("", response_model=UserPreferences)
async def update_preferences(
    payload: UpdatePreferencesRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[PreferencesService, Depends(get_preferences_service)],
) -> UserPreferences:
    return await service.update_preferences(
        user_id=current_user.id,
        payload=payload,
        now=datetime.now(UTC),
    )
