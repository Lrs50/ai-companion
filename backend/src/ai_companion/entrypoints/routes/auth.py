from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from ai_companion.domain.auth import AuthResponse, LoginRequest, RegisterRequest, User
from ai_companion.entrypoints.deps import (
    RuntimeDeps,
    get_auth_service,
    get_current_user,
    get_runtime_deps,
)
from ai_companion.services.auth import AuthService

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session_cookie(response: Response, deps: RuntimeDeps, raw_token: str) -> None:
    response.set_cookie(
        key=deps.settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=deps.settings.session_cookie_secure,
        max_age=deps.settings.session_ttl_days * 24 * 60 * 60,
        path="/",
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    response: Response,
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthResponse:
    user, raw_token = await auth_service.register(payload, now=datetime.now(UTC))
    _set_session_cookie(response, deps, raw_token)
    return AuthResponse(user=user)


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthResponse:
    user, raw_token = await auth_service.login(payload, now=datetime.now(UTC))
    _set_session_cookie(response, deps, raw_token)
    return AuthResponse(user=user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> Response:
    token = request.cookies.get(deps.settings.session_cookie_name)
    await auth_service.logout(token)
    response.delete_cookie(key=deps.settings.session_cookie_name, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=AuthResponse)
async def me(current_user: Annotated[User, Depends(get_current_user)]) -> AuthResponse:
    return AuthResponse(user=current_user)
