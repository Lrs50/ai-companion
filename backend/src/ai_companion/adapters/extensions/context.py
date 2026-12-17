import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx

from ai_companion.adapters.crypto import FernetSecretCipher
from ai_companion.adapters.extensions.oauth import OAuthManager
from ai_companion.domain.companion import CompanionMood
from ai_companion.domain.extensions import (
    ExtensionRepository,
    LoadedExtension,
    StoredOAuthTokens,
    UserExtensionRowData,
)
from ai_companion.domain.sdk import (
    ExtensionEvent,
    ExtensionRecord,
    HttpResponse,
    RecordInput,
)


class HostExtensionHttpClient:
    def __init__(self, *, timeout_seconds: float = 15.0) -> None:
        self._timeout = timeout_seconds

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.request(
                method,
                url,
                headers=headers,
                params=params,
                json=json_body,
            )
        json_data: object | None = None
        try:
            json_data = response.json()
        except ValueError:
            json_data = None
        return HttpResponse(
            status_code=response.status_code,
            text=response.text,
            headers=dict(response.headers),
            json_data=json_data,
        )

    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> HttpResponse:
        return await self._request("GET", url, headers=headers, params=params)

    async def post(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        return await self._request("POST", url, headers=headers, json_body=json_body)

    async def put(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        return await self._request("PUT", url, headers=headers, json_body=json_body)

    async def patch(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        return await self._request("PATCH", url, headers=headers, json_body=json_body)

    async def delete(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        return await self._request("DELETE", url, headers=headers)


class HostExtensionRecordStore:
    def __init__(
        self,
        *,
        repo: ExtensionRepository,
        user_id: str,
        extension_id: str,
        now_fn: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._user_id = user_id
        self._extension_id = extension_id
        self._now_fn = now_fn

    async def upsert(self, record: RecordInput) -> ExtensionRecord:
        return await self._repo.upsert_record(
            user_id=self._user_id,
            extension_id=self._extension_id,
            record=record,
            synced_at=self._now_fn(),
        )

    async def upsert_many(self, records: list[RecordInput]) -> int:
        return await self._repo.upsert_records(
            user_id=self._user_id,
            extension_id=self._extension_id,
            records=records,
            synced_at=self._now_fn(),
        )

    async def replace_type(self, record_type: str, records: list[RecordInput]) -> int:
        return await self._repo.replace_records_by_type(
            user_id=self._user_id,
            extension_id=self._extension_id,
            record_type=record_type,
            records=records,
            synced_at=self._now_fn(),
        )

    async def delete(self, external_id: str) -> bool:
        return await self._repo.delete_record(
            user_id=self._user_id,
            extension_id=self._extension_id,
            external_id=external_id,
        )

    async def query(
        self,
        *,
        record_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 50,
        order: Literal["asc", "desc"] = "asc",
    ) -> list[ExtensionRecord]:
        return await self._repo.query_records(
            user_id=self._user_id,
            extension_id=self._extension_id,
            record_type=record_type,
            since=since,
            until=until,
            limit=limit,
            order=order,
        )


class HostExtensionSecretStore:
    def __init__(self, secrets_map: dict[str, str]) -> None:
        self._secrets = dict(secrets_map)

    async def get(self, key: str) -> str | None:
        return self._secrets.get(key)


class HostExtensionOAuthClient:
    def __init__(
        self,
        *,
        extension: LoadedExtension,
        user_row: UserExtensionRowData | None,
        repo: ExtensionRepository,
        cipher: FernetSecretCipher,
        oauth_manager: OAuthManager,
        now_fn: Callable[[], datetime],
    ) -> None:
        self._extension = extension
        self._user_row = user_row
        self._repo = repo
        self._cipher = cipher
        self._oauth_manager = oauth_manager
        self._now_fn = now_fn

    def _decrypt_tokens(self) -> StoredOAuthTokens | None:
        if self._user_row is None or not self._user_row.oauth_encrypted:
            return None
        raw = self._cipher.decrypt(self._user_row.oauth_encrypted)
        return StoredOAuthTokens.model_validate(json.loads(raw))

    async def is_connected(self) -> bool:
        return self._decrypt_tokens() is not None

    async def access_token(self) -> str | None:
        tokens = self._decrypt_tokens()
        if tokens is None or self._user_row is None:
            return None

        now = self._now_fn()
        needs_refresh = (
            tokens.expires_at is not None
            and tokens.expires_at <= now + timedelta(seconds=60)
            and bool(tokens.refresh_token)
        )
        if needs_refresh:
            refreshed = await self._oauth_manager.refresh_tokens(
                extension=self._extension,
                tokens=tokens,
                now=now,
            )
            updated_row = self._user_row.model_copy(
                update={
                    "oauth_encrypted": self._cipher.encrypt(refreshed.model_dump_json()),
                    "oauth_expires_at": refreshed.expires_at,
                    "updated_at": now,
                }
            )
            self._user_row = await self._repo.upsert_user_extension(updated_row)
            return refreshed.access_token

        return tokens.access_token


class HostExtensionCompanionBridge:
    def __init__(
        self,
        *,
        extension: LoadedExtension,
        on_mood_hint: Callable[[CompanionMood, str | None], Awaitable[None]] | None = None,
    ) -> None:
        self._fallback_map: dict[str, CompanionMood] = {
            state.id: state.fallback for state in extension.manifest.companion_states
        }
        self._on_mood_hint = on_mood_hint
        self.emitted_states: list[tuple[str, CompanionMood, str | None]] = []

    async def set_state(self, state_id: str, *, perch: str | None = None) -> None:
        fallback_mood = self._fallback_map.get(state_id, "idle")
        self.emitted_states.append((state_id, fallback_mood, perch))
        if self._on_mood_hint is not None:
            await self._on_mood_hint(fallback_mood, perch)


class HostExtensionEventEmitter:
    def __init__(
        self,
        *,
        extension_id: str,
        now_fn: Callable[[], datetime],
        on_event: Callable[[ExtensionEvent], None] | None = None,
    ) -> None:
        self._extension_id = extension_id
        self._now_fn = now_fn
        self._on_event = on_event

    async def emit(
        self,
        event_type: str,
        payload: dict[str, object] | None = None,
    ) -> None:
        cleaned = event_type.strip()
        if not cleaned or self._on_event is None:
            return
        event = ExtensionEvent(
            extension_id=self._extension_id,
            event_type=cleaned,
            payload=dict(payload) if payload is not None else {},
            occurred_at=self._now_fn(),
        )
        self._on_event(event)


class HostExtensionContext:
    def __init__(
        self,
        *,
        user_id: str,
        extension: LoadedExtension,
        user_row: UserExtensionRowData | None,
        repo: ExtensionRepository,
        cipher: FernetSecretCipher,
        oauth_manager: OAuthManager,
        now_fn: Callable[[], datetime] | None = None,
        on_mood_hint: Callable[[CompanionMood, str | None], Awaitable[None]] | None = None,
        on_event: Callable[[ExtensionEvent], None] | None = None,
    ) -> None:
        self._user_id = user_id
        self._extension_id = extension.manifest.id
        self._now_fn = now_fn or (lambda: datetime.now(UTC))
        self._config: dict[str, object] = dict(user_row.config_json) if user_row is not None else {}
        self._http = HostExtensionHttpClient()
        self._records = HostExtensionRecordStore(
            repo=repo,
            user_id=user_id,
            extension_id=extension.manifest.id,
            now_fn=self._now_fn,
        )
        secrets_map = (
            cipher.decrypt_dict(user_row.secrets_encrypted) if user_row is not None else {}
        )
        self._secrets = HostExtensionSecretStore(secrets_map)
        self._oauth = HostExtensionOAuthClient(
            extension=extension,
            user_row=user_row,
            repo=repo,
            cipher=cipher,
            oauth_manager=oauth_manager,
            now_fn=self._now_fn,
        )
        self._companion = HostExtensionCompanionBridge(
            extension=extension,
            on_mood_hint=on_mood_hint,
        )
        self._events = HostExtensionEventEmitter(
            extension_id=extension.manifest.id,
            now_fn=self._now_fn,
            on_event=on_event,
        )

    @property
    def user_id(self) -> str:
        return self._user_id

    @property
    def extension_id(self) -> str:
        return self._extension_id

    @property
    def config(self) -> dict[str, object]:
        return self._config

    @property
    def http(self) -> HostExtensionHttpClient:
        return self._http

    @property
    def records(self) -> HostExtensionRecordStore:
        return self._records

    @property
    def secrets(self) -> HostExtensionSecretStore:
        return self._secrets

    @property
    def oauth(self) -> HostExtensionOAuthClient:
        return self._oauth

    @property
    def companion(self) -> HostExtensionCompanionBridge:
        return self._companion

    @property
    def events(self) -> HostExtensionEventEmitter:
        return self._events

    def now(self) -> datetime:
        return self._now_fn()


class HostExtensionContextFactory:
    def __init__(
        self,
        *,
        repo: ExtensionRepository,
        cipher: FernetSecretCipher,
        oauth_manager: OAuthManager,
    ) -> None:
        self._repo = repo
        self._cipher = cipher
        self._oauth_manager = oauth_manager

    def build(
        self,
        *,
        user_id: str,
        extension: LoadedExtension,
        user_row: UserExtensionRowData | None,
        now: datetime,
        on_event: Callable[[ExtensionEvent], None] | None = None,
    ) -> HostExtensionContext:
        return HostExtensionContext(
            user_id=user_id,
            extension=extension,
            user_row=user_row,
            repo=self._repo,
            cipher=self._cipher,
            oauth_manager=self._oauth_manager,
            now_fn=lambda: now,
            on_event=on_event,
        )
