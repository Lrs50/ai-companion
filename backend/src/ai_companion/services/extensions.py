import logging
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from ai_companion.domain.agent import ToolExecutionResult
from ai_companion.domain.errors import NotFoundError, ValidationError
from ai_companion.domain.extensions import (
    ExtensionCatalogItem,
    ExtensionContextFactory,
    ExtensionOAuthPort,
    ExtensionRegistry,
    ExtensionRepository,
    ExtensionSyncResult,
    LoadedExtension,
    RegisteredExtensionTool,
    SecretCipher,
    StoredWorldStateSlice,
    UpdateExtensionConfigRequest,
    UserExtensionRowData,
    UserExtensionState,
    WidgetActionResponse,
    WidgetDataResponse,
)
from ai_companion.domain.sdk import BreakdownWidget, ChartWidget, KpiWidget, ListWidget

logger = logging.getLogger(__name__)

_SYNC_ERROR_MESSAGE = "Could not sync right now. Try again in a moment."
_WIDGET_ERROR_MESSAGE = "Could not load this widget right now."


def _to_public_state(
    extension_id: str,
    row: UserExtensionRowData | None,
    cipher: SecretCipher,
) -> UserExtensionState:
    if row is None:
        return UserExtensionState(extension_id=extension_id)

    secret_keys: list[str] = []
    if row.secrets_encrypted:
        try:
            secret_keys = sorted(cipher.decrypt_dict(row.secrets_encrypted).keys())
        except Exception:
            secret_keys = []

    return UserExtensionState(
        extension_id=extension_id,
        enabled=row.enabled,
        config=dict(row.config_json),
        configured_secret_keys=secret_keys,
        oauth_connected=bool(row.oauth_encrypted),
        oauth_expires_at=row.oauth_expires_at,
        sync_status=row.sync_status,
        last_error=_SYNC_ERROR_MESSAGE if row.sync_status == "error" else None,
        last_synced_at=row.last_synced_at,
    )


def _is_payload_empty(payload: object) -> bool:
    if isinstance(payload, ListWidget):
        return len(payload.items) == 0
    if isinstance(payload, BreakdownWidget):
        return len(payload.items) == 0
    if isinstance(payload, ChartWidget):
        return len(payload.labels) == 0 or len(payload.series) == 0
    if isinstance(payload, KpiWidget):
        return not payload.value.strip()
    return False


def _serialize_widget_payload(payload: object) -> dict[str, object]:
    if isinstance(payload, BaseModel):
        dumped = payload.model_dump(mode="json")
        return {str(k): v for k, v in dumped.items()}
    if isinstance(payload, dict):
        return {str(k): v for k, v in payload.items()}
    return {"value": payload}


class ExtensionService:
    def __init__(
        self,
        *,
        registry: ExtensionRegistry,
        repo: ExtensionRepository,
        cipher: SecretCipher,
        oauth: ExtensionOAuthPort,
        context_factory: ExtensionContextFactory,
    ) -> None:
        self._registry = registry
        self._repo = repo
        self._cipher = cipher
        self._oauth = oauth
        self._context_factory = context_factory

    def _require_extension(self, extension_id: str) -> LoadedExtension:
        ext = self._registry.get(extension_id)
        if ext is None:
            raise NotFoundError(f"Extension '{extension_id}' was not found.")
        return ext

    def _build_catalog_item(
        self,
        ext: LoadedExtension,
        row: UserExtensionRowData | None,
    ) -> ExtensionCatalogItem:
        oauth_configured = (
            self._oauth.is_provider_configured(ext.manifest.auth.provider)
            if ext.manifest.auth is not None
            else False
        )
        return ExtensionCatalogItem(
            manifest=ext.manifest,
            state=_to_public_state(ext.manifest.id, row, self._cipher),
            oauth_configured=oauth_configured,
            asset_base_url=f"/api/extensions/{ext.manifest.id}/assets",
        )

    async def list_catalog(self, *, user_id: str) -> list[ExtensionCatalogItem]:
        rows = await self._repo.list_user_extensions(user_id=user_id)
        row_map = {row.extension_id: row for row in rows}
        return [
            self._build_catalog_item(ext, row_map.get(ext.manifest.id))
            for ext in self._registry.list_extensions()
        ]

    async def get_catalog_item(
        self,
        *,
        user_id: str,
        extension_id: str,
    ) -> ExtensionCatalogItem:
        ext = self._require_extension(extension_id)
        row = await self._repo.get_user_extension(user_id=user_id, extension_id=extension_id)
        return self._build_catalog_item(ext, row)

    async def update_config(
        self,
        *,
        user_id: str,
        extension_id: str,
        payload: UpdateExtensionConfigRequest,
        now: datetime,
    ) -> ExtensionCatalogItem:
        ext = self._require_extension(extension_id)
        existing = await self._repo.get_user_extension(user_id=user_id, extension_id=extension_id)

        next_config = dict(existing.config_json) if existing is not None else {}
        if payload.config is not None:
            next_config.update(payload.config)

        existing_secrets = (
            self._cipher.decrypt_dict(existing.secrets_encrypted) if existing is not None else {}
        )
        if payload.secrets is not None:
            for key, value in payload.secrets.items():
                if value == "":
                    existing_secrets.pop(key, None)
                else:
                    existing_secrets[key] = value
        next_secrets_encrypted = (
            self._cipher.encrypt_dict(existing_secrets) if existing_secrets else None
        )

        next_enabled = (
            payload.enabled
            if payload.enabled is not None
            else (existing.enabled if existing is not None else True)
        )

        saved = await self._repo.upsert_user_extension(
            UserExtensionRowData(
                user_id=user_id,
                extension_id=extension_id,
                enabled=next_enabled,
                config_json=next_config,
                secrets_encrypted=next_secrets_encrypted,
                oauth_encrypted=existing.oauth_encrypted if existing is not None else None,
                oauth_expires_at=existing.oauth_expires_at if existing is not None else None,
                sync_status=existing.sync_status if existing is not None else "idle",
                last_error=existing.last_error if existing is not None else None,
                last_synced_at=existing.last_synced_at if existing is not None else None,
                updated_at=now,
            )
        )
        return self._build_catalog_item(ext, saved)

    def start_oauth(
        self,
        *,
        user_id: str,
        extension_id: str,
        redirect_uri: str,
        now: datetime,
    ) -> str:
        ext = self._require_extension(extension_id)
        return self._oauth.start_flow(
            user_id=user_id,
            extension=ext,
            redirect_uri=redirect_uri,
            now=now,
        )

    async def finish_oauth(
        self,
        *,
        user_id: str,
        state: str,
        code: str,
        now: datetime,
    ) -> ExtensionCatalogItem:
        extension_id, tokens = await self._oauth.complete_callback(
            user_id=user_id,
            state=state,
            code=code,
            registry=self._registry,
            now=now,
        )
        ext = self._require_extension(extension_id)
        existing = await self._repo.get_user_extension(user_id=user_id, extension_id=extension_id)
        saved = await self._repo.upsert_user_extension(
            UserExtensionRowData(
                user_id=user_id,
                extension_id=extension_id,
                enabled=True,
                config_json=dict(existing.config_json) if existing is not None else {},
                secrets_encrypted=existing.secrets_encrypted if existing is not None else None,
                oauth_encrypted=self._cipher.encrypt(tokens.model_dump_json()),
                oauth_expires_at=tokens.expires_at,
                sync_status="idle",
                last_error=None,
                last_synced_at=existing.last_synced_at if existing is not None else None,
                updated_at=now,
            )
        )
        await self.sync_extension(user_id=user_id, extension_id=extension_id, now=now)
        refreshed = await self._repo.get_user_extension(user_id=user_id, extension_id=extension_id)
        return self._build_catalog_item(ext, refreshed or saved)

    async def disconnect_oauth(
        self,
        *,
        user_id: str,
        extension_id: str,
        now: datetime,
    ) -> ExtensionCatalogItem:
        ext = self._require_extension(extension_id)
        existing = await self._repo.get_user_extension(user_id=user_id, extension_id=extension_id)
        if existing is None:
            return self._build_catalog_item(ext, None)
        saved = await self._repo.upsert_user_extension(
            existing.model_copy(
                update={
                    "oauth_encrypted": None,
                    "oauth_expires_at": None,
                    "sync_status": "idle",
                    "last_error": None,
                    "updated_at": now,
                }
            )
        )
        return self._build_catalog_item(ext, saved)

    async def _refresh_summary_slice(
        self,
        *,
        user_id: str,
        ext: LoadedExtension,
        user_row: UserExtensionRowData | None,
        now: datetime,
    ) -> str | None:
        if ext.summarize_handler is None:
            return None
        ctx = self._context_factory.build(
            user_id=user_id,
            extension=ext,
            user_row=user_row,
            now=now,
        )
        slice_data = await ext.summarize_handler(ctx, now)
        await self._repo.upsert_world_state_slice(
            user_id=user_id,
            extension_id=ext.manifest.id,
            slice_data=slice_data,
            updated_at=now,
        )
        return slice_data.summary

    async def sync_extension(
        self,
        *,
        user_id: str,
        extension_id: str,
        now: datetime,
    ) -> ExtensionSyncResult:
        ext = self._require_extension(extension_id)
        row = await self._repo.get_user_extension(user_id=user_id, extension_id=extension_id)
        base_row = row or UserExtensionRowData(
            user_id=user_id,
            extension_id=extension_id,
            enabled=True,
            updated_at=now,
        )
        ctx = self._context_factory.build(
            user_id=user_id,
            extension=ext,
            user_row=base_row,
            now=now,
        )
        try:
            if ext.sync_handler is not None:
                await ext.sync_handler(ctx, now)
            summary = await self._refresh_summary_slice(
                user_id=user_id,
                ext=ext,
                user_row=base_row,
                now=now,
            )
            latest = await self._repo.get_user_extension(user_id=user_id, extension_id=extension_id)
            target_row = latest or base_row
            saved = await self._repo.upsert_user_extension(
                target_row.model_copy(
                    update={
                        "enabled": True,
                        "sync_status": "ok",
                        "last_error": None,
                        "last_synced_at": now,
                        "updated_at": now,
                    }
                )
            )
            return ExtensionSyncResult(
                extension_id=extension_id,
                sync_status=saved.sync_status,
                last_synced_at=saved.last_synced_at,
                last_error=None,
                summary=summary,
            )
        except Exception as exc:
            logger.exception(
                "Extension sync failed for extension=%s user=%s: %s",
                extension_id,
                user_id,
                exc,
            )
            saved = await self._repo.upsert_user_extension(
                base_row.model_copy(
                    update={
                        "sync_status": "error",
                        "last_error": _SYNC_ERROR_MESSAGE,
                        "updated_at": now,
                    }
                )
            )
            return ExtensionSyncResult(
                extension_id=extension_id,
                sync_status=saved.sync_status,
                last_synced_at=saved.last_synced_at,
                last_error=_SYNC_ERROR_MESSAGE,
            )

    async def sync_all_extensions(
        self,
        *,
        user_id: str,
        now: datetime,
    ) -> list[ExtensionSyncResult]:
        rows = await self._repo.list_user_extensions(user_id=user_id)
        results: list[ExtensionSyncResult] = []
        for row in rows:
            if not row.enabled:
                continue
            ext = self._registry.get(row.extension_id)
            if ext is None or ext.sync_handler is None:
                continue
            result = await self.sync_extension(
                user_id=user_id,
                extension_id=row.extension_id,
                now=now,
            )
            results.append(result)
        return results

    async def sync_due_extensions(self, *, now: datetime) -> int:
        enabled_rows = await self._repo.list_enabled_user_extensions()
        synced_count = 0
        for row in enabled_rows:
            ext = self._registry.get(row.extension_id)
            if ext is None or ext.sync_handler is None:
                continue
            interval = timedelta(minutes=ext.manifest.sync_interval_minutes)
            if row.last_synced_at is not None and (now - row.last_synced_at) < interval:
                continue
            await self.sync_extension(
                user_id=row.user_id,
                extension_id=row.extension_id,
                now=now,
            )
            synced_count += 1
        return synced_count

    async def get_widget_data(
        self,
        *,
        user_id: str,
        extension_id: str,
        widget_id: str,
        widget_config: dict[str, object],
        now: datetime,
    ) -> WidgetDataResponse:
        ext = self._require_extension(extension_id)
        widget_decl = next((w for w in ext.manifest.widgets if w.id == widget_id), None)
        handler = ext.widget_handlers.get(widget_id)
        if widget_decl is None or handler is None:
            raise NotFoundError(
                f"Widget '{widget_id}' was not found on extension '{extension_id}'."
            )

        row = await self._repo.get_user_extension(user_id=user_id, extension_id=extension_id)
        ctx = self._context_factory.build(
            user_id=user_id,
            extension=ext,
            user_row=row,
            now=now,
        )
        try:
            payload = await handler(ctx, widget_config, now)
            serialized = _serialize_widget_payload(payload)
            has_sync_error = row is not None and row.sync_status == "error"
            if _is_payload_empty(payload):
                status_val: Literal["ready", "empty", "stale", "error"] = (
                    "error" if has_sync_error else "empty"
                )
            elif has_sync_error:
                status_val = "stale"
            else:
                status_val = "ready"
            return WidgetDataResponse(
                extension_id=extension_id,
                widget_id=widget_id,
                renderer=widget_decl.renderer,
                status=status_val,
                payload=serialized,
                error_message=_SYNC_ERROR_MESSAGE if has_sync_error else None,
                last_synced_at=row.last_synced_at if row is not None else None,
            )
        except Exception as exc:
            logger.exception(
                "Widget data fetch failed for extension=%s widget=%s user=%s: %s",
                extension_id,
                widget_id,
                user_id,
                exc,
            )
            return WidgetDataResponse(
                extension_id=extension_id,
                widget_id=widget_id,
                renderer=widget_decl.renderer,
                status="error",
                error_message=_WIDGET_ERROR_MESSAGE,
                last_synced_at=row.last_synced_at if row is not None else None,
            )

    async def run_widget_action(
        self,
        *,
        user_id: str,
        extension_id: str,
        action_name: str,
        payload: dict[str, object],
        now: datetime,
    ) -> WidgetActionResponse:
        ext = self._require_extension(extension_id)
        handler = ext.action_handlers.get(action_name)
        if handler is None:
            raise NotFoundError(
                f"Action '{action_name}' was not found on extension '{extension_id}'."
            )

        row = await self._repo.get_user_extension(user_id=user_id, extension_id=extension_id)
        ctx = self._context_factory.build(
            user_id=user_id,
            extension=ext,
            user_row=row,
            now=now,
        )
        data = await handler(ctx, payload, now)
        try:
            await self._refresh_summary_slice(user_id=user_id, ext=ext, user_row=row, now=now)
        except Exception:
            logger.exception("Post-action summarize failed for extension=%s", extension_id)
        return WidgetActionResponse(ok=True, data=data)

    async def list_active_tools_for_user(self, *, user_id: str) -> list[RegisteredExtensionTool]:
        rows = await self._repo.list_user_extensions(user_id=user_id)
        enabled_ids = {row.extension_id for row in rows if row.enabled}
        tools: list[RegisteredExtensionTool] = []
        for ext in self._registry.list_extensions():
            if ext.manifest.id in enabled_ids:
                tools.extend(ext.tools)
        return tools

    async def execute_agent_tool(
        self,
        *,
        user_id: str,
        tool_name: str,
        arguments: dict[str, object],
        now: datetime,
    ) -> tuple[str, ToolExecutionResult] | None:
        active_tools = await self.list_active_tools_for_user(user_id=user_id)
        match = next((tool for tool in active_tools if tool.schema.name == tool_name), None)
        if match is None:
            return None

        ext = self._require_extension(match.extension_id)
        row = await self._repo.get_user_extension(user_id=user_id, extension_id=ext.manifest.id)
        ctx = self._context_factory.build(
            user_id=user_id,
            extension=ext,
            user_row=row,
            now=now,
        )
        try:
            result = await match.handler(ctx, **arguments)
            try:
                await self._refresh_summary_slice(user_id=user_id, ext=ext, user_row=row, now=now)
            except Exception:
                logger.exception("Post-tool summarize failed for extension=%s", ext.manifest.id)
            if isinstance(result, dict):
                data = {str(k): v for k, v in result.items()}
                summary = str(data.get("summary") or f"Completed {match.schema.label}.")
            else:
                data = {"result": result}
                summary = f"Completed {match.schema.label}."
            return (ext.manifest.name, ToolExecutionResult(ok=True, summary=summary, data=data))
        except TypeError as exc:
            raise ValidationError(f"Invalid parameters for '{tool_name}': {exc}") from exc
        except Exception as exc:
            logger.exception("Extension tool '%s' failed for user %s", tool_name, user_id)
            return (
                ext.manifest.name,
                ToolExecutionResult(ok=False, summary=str(exc)[:240] or "Extension tool failed."),
            )

    async def list_world_state_slices(self, *, user_id: str) -> list[StoredWorldStateSlice]:
        return await self._repo.list_world_state_slices(user_id=user_id)
