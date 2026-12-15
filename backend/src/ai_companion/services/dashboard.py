import uuid
from datetime import datetime

from ai_companion.domain.dashboard import (
    CORE_WIDGET_IDS,
    GRID_COLUMNS,
    BatchLayoutRequest,
    CardConfig,
    CreateCardRequest,
    CreateSpaceRequest,
    DashboardCard,
    DashboardRepository,
    DashboardSpace,
    UpdateCardRequest,
    UpdateSpaceRequest,
    default_card_config,
)
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.extensions import ExtensionRegistry


def _validate_bounds(*, x: int, w: int) -> None:
    if x + w > GRID_COLUMNS:
        raise ValidationError(f"Card x + w ({x + w}) exceeds {GRID_COLUMNS} grid columns.")


class DashboardService:
    def __init__(
        self,
        repo: DashboardRepository,
        *,
        extension_registry: ExtensionRegistry | None = None,
    ) -> None:
        self._repo = repo
        self._extension_registry = extension_registry

    async def list_spaces(self, user_id: str) -> list[DashboardSpace]:
        return await self._repo.list_spaces(user_id)

    async def create_space(
        self,
        *,
        user_id: str,
        payload: CreateSpaceRequest,
        now: datetime,
    ) -> DashboardSpace:
        name = payload.name.strip()
        if not name:
            raise ValidationError("Workspace name cannot be empty.")
        existing = await self._repo.list_spaces(user_id)
        next_pos = max((space.position for space in existing), default=-1) + 1
        return await self._repo.create_space(
            space_id=str(uuid.uuid4()),
            user_id=user_id,
            name=name,
            position=next_pos,
            created_at=now,
        )

    async def rename_space(
        self,
        *,
        user_id: str,
        space_id: str,
        payload: UpdateSpaceRequest,
    ) -> DashboardSpace:
        name = payload.name.strip()
        if not name:
            raise ValidationError("Workspace name cannot be empty.")
        updated = await self._repo.rename_space(user_id=user_id, space_id=space_id, name=name)
        if updated is None:
            raise NotFoundError("Workspace not found.")
        return updated

    async def delete_space(self, *, user_id: str, space_id: str) -> None:
        spaces = await self._repo.list_spaces(user_id)
        if not any(space.id == space_id for space in spaces):
            raise NotFoundError("Workspace not found.")
        if len(spaces) <= 1:
            raise ValidationError("You must keep at least one workspace.")
        await self._repo.delete_space(user_id=user_id, space_id=space_id)

    async def list_cards(self, *, user_id: str, space_id: str) -> list[DashboardCard]:
        space = await self._repo.get_space(user_id, space_id)
        if space is None:
            raise NotFoundError("Workspace not found.")
        return await self._repo.list_cards(user_id=user_id, space_id=space_id)

    async def create_card(
        self,
        *,
        user_id: str,
        space_id: str,
        payload: CreateCardRequest,
        now: datetime,
    ) -> DashboardCard:
        space = await self._repo.get_space(user_id, space_id)
        if space is None:
            raise NotFoundError("Workspace not found.")
        _validate_bounds(x=payload.x, w=payload.w)
        resolved_extension_id = payload.extension_id
        resolved_config: CardConfig

        if payload.widget_id in CORE_WIDGET_IDS:
            resolved_extension_id = None
            resolved_config = default_card_config(payload.widget_id, payload.config)
        else:
            owner = (
                self._extension_registry.find_widget_owner(payload.widget_id)
                if self._extension_registry is not None
                else None
            )
            if owner is None:
                raise ValidationError(f"Unknown widget '{payload.widget_id}'.")
            ext, widget_decl = owner
            resolved_extension_id = ext.manifest.id
            defaults: dict[str, str | int | float | bool | None] = {
                key: spec.default
                for key, spec in widget_decl.config_schema.items()
                if spec.default is not None
            }
            if payload.config.widget_config:
                defaults.update(payload.config.widget_config)
            resolved_config = CardConfig(
                title=payload.config.title or widget_decl.name,
                widget_config=defaults,
            )

        card = DashboardCard(
            id=str(uuid.uuid4()),
            user_id=user_id,
            space_id=space_id,
            extension_id=resolved_extension_id,
            widget_id=payload.widget_id,
            x=payload.x,
            y=payload.y,
            w=payload.w,
            h=payload.h,
            config=resolved_config,
            created_at=now,
            updated_at=now,
        )
        return await self._repo.create_card(card)

    async def update_card(
        self,
        *,
        user_id: str,
        card_id: str,
        payload: UpdateCardRequest,
        now: datetime,
    ) -> DashboardCard:
        existing = await self._repo.get_card(user_id=user_id, card_id=card_id)
        if existing is None:
            raise NotFoundError("Card not found.")
        next_x = payload.x if payload.x is not None else existing.x
        next_y = payload.y if payload.y is not None else existing.y
        next_w = payload.w if payload.w is not None else existing.w
        next_h = payload.h if payload.h is not None else existing.h
        _validate_bounds(x=next_x, w=next_w)
        next_config = payload.config if payload.config is not None else existing.config
        updated = await self._repo.update_card(
            user_id=user_id,
            card_id=card_id,
            x=next_x,
            y=next_y,
            w=next_w,
            h=next_h,
            config=next_config,
            updated_at=now,
        )
        if updated is None:
            raise NotFoundError("Card not found.")
        return updated

    async def delete_card(self, *, user_id: str, card_id: str) -> None:
        deleted = await self._repo.delete_card(user_id=user_id, card_id=card_id)
        if not deleted:
            raise NotFoundError("Card not found.")

    async def update_layout(
        self,
        *,
        user_id: str,
        space_id: str,
        payload: BatchLayoutRequest,
        now: datetime,
    ) -> list[DashboardCard]:
        space = await self._repo.get_space(user_id, space_id)
        if space is None:
            raise NotFoundError("Workspace not found.")
        for item in payload.items:
            _validate_bounds(x=item.x, w=item.w)
        return await self._repo.update_layout(
            user_id=user_id,
            space_id=space_id,
            items=payload.items,
            updated_at=now,
        )
