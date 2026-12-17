import base64
import hashlib
import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol
from urllib.parse import urlencode

from pydantic import BaseModel, Field, model_validator

from ai_companion.domain.agent import ToolSchema
from ai_companion.domain.companion import CompanionMood
from ai_companion.domain.sdk import (
    AgentToolHandler,
    ExtensionContext,
    ExtensionEvent,
    ExtensionRecord,
    RecordInput,
    SummarizeHandler,
    SyncHandler,
    WidgetActionHandler,
    WidgetHandler,
    WorldStateSlice,
)

WidgetRenderer = Literal["kpi", "chart", "breakdown", "list", "custom"]
OAuthProviderPreset = Literal["google", "github", "custom"]
ConfigFieldType = Literal["text", "secret", "select", "boolean"]
ExtensionSyncStatus = Literal["idle", "ok", "error"]


@dataclass(frozen=True)
class OAuthProviderEndpoints:
    authorize_url: str
    token_url: str
    extra_auth_params: tuple[tuple[str, str], ...] = ()


OAUTH_PROVIDER_PRESETS: dict[str, OAuthProviderEndpoints] = {
    "google": OAuthProviderEndpoints(
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        extra_auth_params=(("access_type", "offline"), ("prompt", "consent")),
    ),
    "github": OAuthProviderEndpoints(
        authorize_url="https://github.com/login/oauth/authorize",
        token_url="https://github.com/login/oauth/access_token",
    ),
}


class OAuthAuthSpec(BaseModel):
    type: Literal["oauth2"] = "oauth2"
    provider: OAuthProviderPreset
    scopes: list[str] = Field(default_factory=list)
    optional: bool = False
    authorize_url: str | None = None
    token_url: str | None = None

    @model_validator(mode="after")
    def _validate_custom_urls(self) -> "OAuthAuthSpec":
        if self.provider == "custom" and (not self.authorize_url or not self.token_url):
            raise ValueError("Custom OAuth2 provider requires both authorize_url and token_url.")
        return self

    def resolved_endpoints(self) -> OAuthProviderEndpoints:
        if self.provider in OAUTH_PROVIDER_PRESETS:
            preset = OAUTH_PROVIDER_PRESETS[self.provider]
            return OAuthProviderEndpoints(
                authorize_url=self.authorize_url or preset.authorize_url,
                token_url=self.token_url or preset.token_url,
                extra_auth_params=preset.extra_auth_params,
            )
        if not self.authorize_url or not self.token_url:
            raise ValueError("OAuth2 provider is missing authorize_url or token_url.")
        return OAuthProviderEndpoints(
            authorize_url=self.authorize_url,
            token_url=self.token_url,
        )


class ConfigFieldSpec(BaseModel):
    key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=1, max_length=80)
    type: ConfigFieldType = "text"
    description: str | None = Field(default=None, max_length=240)
    default: str | bool | None = None
    required: bool = False
    options: list[str] = Field(default_factory=list)


class WidgetConfigFieldSpec(BaseModel):
    type: Literal["select", "text", "boolean", "number"] = "text"
    label: str = Field(min_length=1, max_length=80)
    options: list[str] = Field(default_factory=list)
    default: str | int | float | bool | None = None


class WidgetDeclaration(BaseModel):
    id: str = Field(min_length=3, max_length=64, pattern=r"^[a-z][a-z0-9_-]*\.[a-z][a-z0-9_]*$")
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=240)
    renderer: WidgetRenderer
    default_w: int = Field(default=4, ge=2, le=12)
    default_h: int = Field(default=3, ge=1, le=20)
    min_w: int = Field(default=2, ge=2, le=12)
    min_h: int = Field(default=1, ge=1, le=20)
    max_w: int = Field(default=12, ge=2, le=12)
    max_h: int = Field(default=12, ge=1, le=20)
    config_schema: dict[str, WidgetConfigFieldSpec] = Field(default_factory=dict)


class CompanionStateDeclaration(BaseModel):
    id: str = Field(min_length=3, max_length=64, pattern=r"^[a-z][a-z0-9_-]*:[a-z][a-z0-9_]*$")
    fallback: CompanionMood


class ExtensionManifest(BaseModel):
    id: str = Field(min_length=2, max_length=48, pattern=r"^[a-z][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=280)
    pixel_icon: str = Field(default="assets/icon.png", min_length=1, max_length=160)
    sync_interval_minutes: int = Field(default=15, ge=1, le=1440)
    auth: OAuthAuthSpec | None = None
    config_fields: list[ConfigFieldSpec] = Field(default_factory=list)
    data_capabilities: list[str] = Field(default_factory=list)
    widgets: list[WidgetDeclaration] = Field(default_factory=list)
    companion_states: list[CompanionStateDeclaration] = Field(default_factory=list)
    events: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_prefixes(self) -> "ExtensionManifest":
        seen_widgets: set[str] = set()
        for widget_decl in self.widgets:
            if not widget_decl.id.startswith(f"{self.id}."):
                raise ValueError(f"Widget id '{widget_decl.id}' must start with '{self.id}.'.")
            if widget_decl.id in seen_widgets:
                raise ValueError(f"Duplicate widget id '{widget_decl.id}'.")
            seen_widgets.add(widget_decl.id)

        for state_decl in self.companion_states:
            if not state_decl.id.startswith(f"{self.id}:"):
                raise ValueError(f"Companion state '{state_decl.id}' must start with '{self.id}:'.")

        seen_events: set[str] = set()
        for event_name in self.events:
            if not re.match(r"^[a-z][a-z0-9_]*$", event_name):
                raise ValueError(
                    f"Event '{event_name}' must be lowercase snake_case (e.g. 'task_completed')."
                )
            if event_name in seen_events:
                raise ValueError(f"Duplicate event '{event_name}'.")
            seen_events.add(event_name)
        return self


class StoredOAuthTokens(BaseModel):
    access_token: str
    refresh_token: str | None = None
    expires_at: datetime | None = None
    token_type: str = "Bearer"
    scope: str | None = None


class UserExtensionRowData(BaseModel):
    user_id: str
    extension_id: str
    enabled: bool = False
    config_json: dict[str, object] = Field(default_factory=dict)
    secrets_encrypted: str | None = None
    oauth_encrypted: str | None = None
    oauth_expires_at: datetime | None = None
    sync_status: ExtensionSyncStatus = "idle"
    last_error: str | None = None
    last_synced_at: datetime | None = None
    updated_at: datetime


class UserExtensionState(BaseModel):
    extension_id: str
    enabled: bool = False
    config: dict[str, object] = Field(default_factory=dict)
    configured_secret_keys: list[str] = Field(default_factory=list)
    oauth_connected: bool = False
    oauth_expires_at: datetime | None = None
    sync_status: ExtensionSyncStatus = "idle"
    last_error: str | None = None
    last_synced_at: datetime | None = None


class StoredWorldStateSlice(BaseModel):
    user_id: str
    extension_id: str
    summary: str
    metrics: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    content_hash: str
    updated_at: datetime


def compute_slice_hash(slice_data: WorldStateSlice) -> str:
    canonical = json.dumps(
        {"summary": slice_data.summary, "metrics": slice_data.metrics},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PkcePair:
    code_verifier: str
    code_challenge: str


def generate_pkce_pair() -> PkcePair:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return PkcePair(code_verifier=verifier, code_challenge=challenge)


def build_oauth_authorize_url(
    *,
    auth_spec: OAuthAuthSpec,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
) -> str:
    endpoints = auth_spec.resolved_endpoints()
    params: list[tuple[str, str]] = [
        ("client_id", client_id),
        ("redirect_uri", redirect_uri),
        ("response_type", "code"),
        ("state", state),
        ("code_challenge", code_challenge),
        ("code_challenge_method", "S256"),
    ]
    if auth_spec.scopes:
        params.append(("scope", " ".join(auth_spec.scopes)))
    params.extend(endpoints.extra_auth_params)
    return f"{endpoints.authorize_url}?{urlencode(params)}"


@dataclass(frozen=True)
class RegisteredExtensionTool:
    extension_id: str
    schema: ToolSchema
    handler: AgentToolHandler


@dataclass
class LoadedExtension:
    manifest: ExtensionManifest
    root_dir: Path
    sync_handler: SyncHandler | None = None
    summarize_handler: SummarizeHandler | None = None
    widget_handlers: dict[str, WidgetHandler] = field(default_factory=dict)
    action_handlers: dict[str, WidgetActionHandler] = field(default_factory=dict)
    tools: list[RegisteredExtensionTool] = field(default_factory=list)


class SecretCipher(Protocol):
    def encrypt(self, plaintext: str) -> str: ...
    def decrypt(self, ciphertext: str) -> str: ...
    def encrypt_dict(self, data: dict[str, str]) -> str: ...
    def decrypt_dict(self, ciphertext: str | None) -> dict[str, str]: ...


class ExtensionCatalogItem(BaseModel):
    manifest: ExtensionManifest
    state: UserExtensionState
    oauth_configured: bool = False
    asset_base_url: str
    capabilities: list[str] = Field(default_factory=list)


class UpdateExtensionConfigRequest(BaseModel):
    enabled: bool | None = None
    config: dict[str, object] | None = None
    secrets: dict[str, str] | None = None


class ExtensionSyncResult(BaseModel):
    extension_id: str
    sync_status: ExtensionSyncStatus
    last_synced_at: datetime | None = None
    last_error: str | None = None
    summary: str | None = None


class WidgetDataRequest(BaseModel):
    config: dict[str, object] = Field(default_factory=dict)


class WidgetDataResponse(BaseModel):
    extension_id: str
    widget_id: str
    renderer: WidgetRenderer
    status: Literal["ready", "empty", "stale", "error"]
    payload: dict[str, object] | None = None
    error_message: str | None = None
    last_synced_at: datetime | None = None


class WidgetActionRequest(BaseModel):
    payload: dict[str, object] = Field(default_factory=dict)


class WidgetActionResponse(BaseModel):
    ok: bool
    data: dict[str, object] = Field(default_factory=dict)


class ExtensionOAuthPort(Protocol):
    def is_provider_configured(self, provider: str) -> bool: ...
    def start_flow(
        self,
        *,
        user_id: str,
        extension: LoadedExtension,
        redirect_uri: str,
        now: datetime,
    ) -> str: ...
    async def complete_callback(
        self,
        *,
        user_id: str,
        state: str,
        code: str,
        registry: "ExtensionRegistry",
        now: datetime,
    ) -> tuple[str, StoredOAuthTokens]: ...


class ExtensionContextFactory(Protocol):
    def build(
        self,
        *,
        user_id: str,
        extension: LoadedExtension,
        user_row: UserExtensionRowData | None,
        now: datetime,
        on_event: Callable[[ExtensionEvent], None] | None = None,
    ) -> ExtensionContext: ...


class ExtensionRegistry(Protocol):
    def list_extensions(self) -> list[LoadedExtension]: ...
    def get(self, extension_id: str) -> LoadedExtension | None: ...
    def find_widget_owner(
        self,
        widget_id: str,
    ) -> tuple[LoadedExtension, WidgetDeclaration] | None: ...


class ExtensionRepository(Protocol):
    async def get_user_extension(
        self,
        *,
        user_id: str,
        extension_id: str,
    ) -> UserExtensionRowData | None: ...

    async def list_user_extensions(self, *, user_id: str) -> list[UserExtensionRowData]: ...

    async def list_enabled_user_extensions(self) -> list[UserExtensionRowData]: ...

    async def upsert_user_extension(
        self,
        row: UserExtensionRowData,
    ) -> UserExtensionRowData: ...

    async def upsert_record(
        self,
        *,
        user_id: str,
        extension_id: str,
        record: RecordInput,
        synced_at: datetime,
    ) -> ExtensionRecord: ...

    async def upsert_records(
        self,
        *,
        user_id: str,
        extension_id: str,
        records: list[RecordInput],
        synced_at: datetime,
    ) -> int: ...

    async def replace_records_by_type(
        self,
        *,
        user_id: str,
        extension_id: str,
        record_type: str,
        records: list[RecordInput],
        synced_at: datetime,
    ) -> int: ...

    async def delete_record(
        self,
        *,
        user_id: str,
        extension_id: str,
        external_id: str,
    ) -> bool: ...

    async def query_records(
        self,
        *,
        user_id: str,
        extension_id: str,
        record_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 50,
        order: Literal["asc", "desc"] = "asc",
    ) -> list[ExtensionRecord]: ...

    async def upsert_world_state_slice(
        self,
        *,
        user_id: str,
        extension_id: str,
        slice_data: WorldStateSlice,
        updated_at: datetime,
    ) -> StoredWorldStateSlice: ...

    async def list_world_state_slices(
        self,
        *,
        user_id: str,
    ) -> list[StoredWorldStateSlice]: ...
