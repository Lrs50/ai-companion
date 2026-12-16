from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse, RedirectResponse

from ai_companion.domain.auth import User
from ai_companion.domain.errors import DomainError
from ai_companion.domain.extensions import (
    ExtensionCatalogItem,
    ExtensionSyncResult,
    UpdateExtensionConfigRequest,
    WidgetActionRequest,
    WidgetActionResponse,
    WidgetDataRequest,
    WidgetDataResponse,
)
from ai_companion.entrypoints.deps import (
    RuntimeDeps,
    get_current_user,
    get_extension_service,
    get_runtime_deps,
)
from ai_companion.services.extensions import ExtensionService

router = APIRouter(prefix="/api/extensions", tags=["extensions"])


def _oauth_callback_uri(deps: RuntimeDeps) -> str:
    base = deps.settings.oauth_redirect_base_url.rstrip("/")
    return f"{base}/api/extensions/oauth/callback"


@router.get("", response_model=list[ExtensionCatalogItem])
async def list_extensions(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
) -> list[ExtensionCatalogItem]:
    return await service.list_catalog(user_id=user.id)


@router.get("/oauth/callback")
async def oauth_callback(
    user: Annotated[User, Depends(get_current_user)],
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
    code: Annotated[str | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
    error: Annotated[str | None, Query()] = None,
) -> RedirectResponse:
    base = deps.settings.oauth_redirect_base_url.rstrip("/")
    if error:
        qs = urlencode({"oauth": "error", "reason": error})
        return RedirectResponse(url=f"{base}/?{qs}", status_code=status.HTTP_302_FOUND)
    if not code or not state:
        qs = urlencode({"oauth": "error", "reason": "missing_code_or_state"})
        return RedirectResponse(url=f"{base}/?{qs}", status_code=status.HTTP_302_FOUND)

    try:
        item = await service.finish_oauth(
            user_id=user.id,
            state=state,
            code=code,
            now=datetime.now(UTC),
        )
    except DomainError as exc:
        qs = urlencode({"oauth": "error", "reason": exc.message})
        return RedirectResponse(url=f"{base}/?{qs}", status_code=status.HTTP_302_FOUND)

    qs = urlencode({"oauth": "connected", "extension": item.manifest.id})
    return RedirectResponse(url=f"{base}/?{qs}", status_code=status.HTTP_302_FOUND)


@router.post("/sync", response_model=list[ExtensionSyncResult])
async def sync_all_extensions(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
) -> list[ExtensionSyncResult]:
    return await service.sync_all_extensions(
        user_id=user.id,
        now=datetime.now(UTC),
    )


@router.get("/{extension_id}", response_model=ExtensionCatalogItem)
async def get_extension(
    extension_id: str,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
) -> ExtensionCatalogItem:
    return await service.get_catalog_item(user_id=user.id, extension_id=extension_id)


@router.put("/{extension_id}/config", response_model=ExtensionCatalogItem)
async def update_extension_config(
    extension_id: str,
    payload: UpdateExtensionConfigRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
) -> ExtensionCatalogItem:
    return await service.update_config(
        user_id=user.id,
        extension_id=extension_id,
        payload=payload,
        now=datetime.now(UTC),
    )


@router.post("/{extension_id}/sync", response_model=ExtensionSyncResult)
async def sync_extension(
    extension_id: str,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
) -> ExtensionSyncResult:
    return await service.sync_extension(
        user_id=user.id,
        extension_id=extension_id,
        now=datetime.now(UTC),
    )


@router.get("/{extension_id}/oauth/start")
async def start_oauth(
    extension_id: str,
    user: Annotated[User, Depends(get_current_user)],
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
) -> RedirectResponse:
    authorize_url = service.start_oauth(
        user_id=user.id,
        extension_id=extension_id,
        redirect_uri=_oauth_callback_uri(deps),
        now=datetime.now(UTC),
    )
    return RedirectResponse(url=authorize_url, status_code=status.HTTP_302_FOUND)


@router.post("/{extension_id}/oauth/disconnect", response_model=ExtensionCatalogItem)
async def disconnect_oauth(
    extension_id: str,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
) -> ExtensionCatalogItem:
    return await service.disconnect_oauth(
        user_id=user.id,
        extension_id=extension_id,
        now=datetime.now(UTC),
    )


@router.post("/{extension_id}/widgets/{widget_id}/data", response_model=WidgetDataResponse)
async def get_widget_data(
    extension_id: str,
    widget_id: str,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
    payload: WidgetDataRequest | None = None,
) -> WidgetDataResponse:
    return await service.get_widget_data(
        user_id=user.id,
        extension_id=extension_id,
        widget_id=widget_id,
        widget_config=payload.config if payload is not None else {},
        now=datetime.now(UTC),
    )


@router.post("/{extension_id}/actions/{action_name}", response_model=WidgetActionResponse)
async def run_widget_action(
    extension_id: str,
    action_name: str,
    payload: WidgetActionRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExtensionService, Depends(get_extension_service)],
) -> WidgetActionResponse:
    return await service.run_widget_action(
        user_id=user.id,
        extension_id=extension_id,
        action_name=action_name,
        payload=payload.payload,
        now=datetime.now(UTC),
    )


@router.get("/{extension_id}/assets/{asset_path:path}")
async def get_extension_asset(
    extension_id: str,
    asset_path: str,
    deps: Annotated[RuntimeDeps, Depends(get_runtime_deps)],
) -> FileResponse:
    ext = deps.extension_registry.get(extension_id)
    if ext is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extension not found.")
    assets_root = (ext.root_dir / "assets").resolve()
    target = (assets_root / asset_path).resolve()
    if not str(target).startswith(str(assets_root)) or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    return FileResponse(target)
