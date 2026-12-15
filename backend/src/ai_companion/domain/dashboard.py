from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

CoreWidgetId = Literal["core.note", "core.checklist", "core.memory"]
CORE_WIDGET_IDS: frozenset[str] = frozenset({"core.note", "core.checklist", "core.memory"})

GRID_COLUMNS = 12


class ChecklistItem(BaseModel):
    id: str
    text: str
    done: bool = False


class CardConfig(BaseModel):
    title: str | None = Field(default=None, max_length=80)
    content: str | None = Field(default=None, max_length=8000)
    items: list[ChecklistItem] | None = None
    category: str | None = Field(default=None, max_length=64)
    widget_config: dict[str, str | int | float | bool | None] | None = None


class DashboardSpace(BaseModel):
    id: str
    user_id: str
    name: str
    position: int
    created_at: datetime


class CreateSpaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class UpdateSpaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class DashboardCard(BaseModel):
    id: str
    user_id: str
    space_id: str
    extension_id: str | None = None
    widget_id: str
    x: int
    y: int
    w: int
    h: int
    config: CardConfig
    created_at: datetime
    updated_at: datetime


class CreateCardRequest(BaseModel):
    widget_id: str = Field(min_length=3, max_length=64)
    extension_id: str | None = None
    x: int = Field(default=0, ge=0, lt=GRID_COLUMNS)
    y: int = Field(default=0, ge=0, le=200)
    w: int = Field(default=4, ge=2, le=GRID_COLUMNS)
    h: int = Field(default=3, ge=1, le=20)
    config: CardConfig = Field(default_factory=CardConfig)


class UpdateCardRequest(BaseModel):
    x: int | None = Field(default=None, ge=0, lt=GRID_COLUMNS)
    y: int | None = Field(default=None, ge=0, le=200)
    w: int | None = Field(default=None, ge=2, le=GRID_COLUMNS)
    h: int | None = Field(default=None, ge=1, le=20)
    config: CardConfig | None = None


class CardLayoutItem(BaseModel):
    id: str
    x: int = Field(ge=0, lt=GRID_COLUMNS)
    y: int = Field(ge=0, le=200)
    w: int = Field(ge=2, le=GRID_COLUMNS)
    h: int = Field(ge=1, le=20)


class BatchLayoutRequest(BaseModel):
    items: list[CardLayoutItem]


def default_card_config(widget_id: str, config: CardConfig) -> CardConfig:
    if widget_id == "core.note":
        return CardConfig(
            title=config.title or "Quick Note",
            content=config.content if config.content is not None else "",
        )
    if widget_id == "core.checklist":
        return CardConfig(
            title=config.title or "Today's Tasks",
            items=config.items if config.items is not None else [],
        )
    if widget_id == "core.memory":
        return CardConfig(
            title=config.title or "Companion Memory",
            category=config.category or "profile",
        )
    return CardConfig(
        title=config.title or widget_id,
        widget_config=dict(config.widget_config) if config.widget_config is not None else {},
    )


class DashboardRepository(Protocol):
    async def list_spaces(self, user_id: str) -> list[DashboardSpace]: ...
    async def get_space(self, user_id: str, space_id: str) -> DashboardSpace | None: ...
    async def create_space(
        self,
        *,
        space_id: str,
        user_id: str,
        name: str,
        position: int,
        created_at: datetime,
    ) -> DashboardSpace: ...
    async def rename_space(
        self,
        *,
        user_id: str,
        space_id: str,
        name: str,
    ) -> DashboardSpace | None: ...
    async def delete_space(self, *, user_id: str, space_id: str) -> bool: ...
    async def list_cards(self, *, user_id: str, space_id: str) -> list[DashboardCard]: ...
    async def get_card(self, *, user_id: str, card_id: str) -> DashboardCard | None: ...
    async def create_card(self, card: DashboardCard) -> DashboardCard: ...
    async def update_card(
        self,
        *,
        user_id: str,
        card_id: str,
        x: int,
        y: int,
        w: int,
        h: int,
        config: CardConfig,
        updated_at: datetime,
    ) -> DashboardCard | None: ...
    async def delete_card(self, *, user_id: str, card_id: str) -> bool: ...
    async def update_layout(
        self,
        *,
        user_id: str,
        space_id: str,
        items: list[CardLayoutItem],
        updated_at: datetime,
    ) -> list[DashboardCard]: ...
