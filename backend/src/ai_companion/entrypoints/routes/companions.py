from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from ai_companion.adapters.companions import FileCompanionCatalog
from ai_companion.domain.companion import CompanionSummary
from ai_companion.domain.errors import NotFoundError
from ai_companion.entrypoints.deps import get_companion_catalog

router = APIRouter(prefix="/api/companions", tags=["companions"])


@router.get("", response_model=list[CompanionSummary])
async def list_companions(
    catalog: Annotated[FileCompanionCatalog, Depends(get_companion_catalog)],
) -> list[CompanionSummary]:
    return catalog.list_companions()


@router.get("/{companion_id}")
async def get_companion(
    companion_id: str,
    catalog: Annotated[FileCompanionCatalog, Depends(get_companion_catalog)],
) -> dict[str, object]:
    profile = catalog.get_companion(companion_id)
    if profile is None:
        raise NotFoundError(f"Companion '{companion_id}' not found.")
    return {
        **profile.manifest_json,
        "asset_base_url": profile.asset_base_url,
    }


@router.get("/{companion_id}/assets/{asset_path:path}")
async def get_companion_asset(
    companion_id: str,
    asset_path: str,
    catalog: Annotated[FileCompanionCatalog, Depends(get_companion_catalog)],
) -> FileResponse:
    resolved = catalog.resolve_asset_path(companion_id, asset_path)
    if resolved is None:
        raise NotFoundError("Companion asset not found.")
    return FileResponse(resolved)
