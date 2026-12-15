import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx

from ai_companion.domain.errors import ValidationError
from ai_companion.domain.extensions import (
    ExtensionRegistry,
    LoadedExtension,
    StoredOAuthTokens,
    build_oauth_authorize_url,
    generate_pkce_pair,
)


@dataclass(frozen=True)
class PendingOAuthFlow:
    state: str
    user_id: str
    extension_id: str
    code_verifier: str
    redirect_uri: str
    expires_at: datetime


class OAuthManager:
    def __init__(
        self,
        *,
        credentials_resolver: Callable[[str], tuple[str, str] | None],
        http_client: httpx.AsyncClient | None = None,
        state_ttl_minutes: int = 10,
    ) -> None:
        self._credentials_resolver = credentials_resolver
        self._http_client = http_client
        self._state_ttl = timedelta(minutes=state_ttl_minutes)
        self._pending: dict[str, PendingOAuthFlow] = {}

    def is_provider_configured(self, provider: str) -> bool:
        return self._credentials_resolver(provider) is not None

    def _prune_expired(self, now: datetime) -> None:
        expired = [state for state, flow in self._pending.items() if flow.expires_at <= now]
        for state in expired:
            self._pending.pop(state, None)

    def start_flow(
        self,
        *,
        user_id: str,
        extension: LoadedExtension,
        redirect_uri: str,
        now: datetime,
    ) -> str:
        auth_spec = extension.manifest.auth
        if auth_spec is None:
            raise ValidationError(f"Extension '{extension.manifest.id}' does not use OAuth.")

        creds = self._credentials_resolver(auth_spec.provider)
        if creds is None:
            raise ValidationError(
                f"OAuth provider '{auth_spec.provider}' is not configured on this server."
            )

        self._prune_expired(now)
        client_id, _client_secret = creds
        pkce = generate_pkce_pair()
        state = secrets.token_urlsafe(32)
        self._pending[state] = PendingOAuthFlow(
            state=state,
            user_id=user_id,
            extension_id=extension.manifest.id,
            code_verifier=pkce.code_verifier,
            redirect_uri=redirect_uri,
            expires_at=now + self._state_ttl,
        )
        return build_oauth_authorize_url(
            auth_spec=auth_spec,
            client_id=client_id,
            redirect_uri=redirect_uri,
            state=state,
            code_challenge=pkce.code_challenge,
        )

    def consume_state(
        self,
        *,
        user_id: str,
        state: str,
        now: datetime,
    ) -> PendingOAuthFlow:
        self._prune_expired(now)
        flow = self._pending.pop(state, None)
        if flow is None or flow.user_id != user_id or flow.expires_at <= now:
            raise ValidationError("OAuth state is invalid or expired. Please try connecting again.")
        return flow

    async def exchange_code(
        self,
        *,
        extension: LoadedExtension,
        flow: PendingOAuthFlow,
        code: str,
        now: datetime,
    ) -> StoredOAuthTokens:
        auth_spec = extension.manifest.auth
        if auth_spec is None:
            raise ValidationError(f"Extension '{extension.manifest.id}' does not use OAuth.")

        creds = self._credentials_resolver(auth_spec.provider)
        if creds is None:
            raise ValidationError(
                f"OAuth provider '{auth_spec.provider}' is not configured on this server."
            )

        client_id, client_secret = creds
        endpoints = auth_spec.resolved_endpoints()
        form_data = {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": flow.redirect_uri,
            "code_verifier": flow.code_verifier,
        }
        payload = await self._post_token_endpoint(endpoints.token_url, form_data)
        return _parse_token_response(payload, now=now)

    async def complete_callback(
        self,
        *,
        user_id: str,
        state: str,
        code: str,
        registry: ExtensionRegistry,
        now: datetime,
    ) -> tuple[str, StoredOAuthTokens]:
        flow = self.consume_state(user_id=user_id, state=state, now=now)
        extension = registry.get(flow.extension_id)
        if extension is None:
            raise ValidationError(f"Unknown extension '{flow.extension_id}'.")
        tokens = await self.exchange_code(
            extension=extension,
            flow=flow,
            code=code,
            now=now,
        )
        return (flow.extension_id, tokens)

    async def refresh_tokens(
        self,
        *,
        extension: LoadedExtension,
        tokens: StoredOAuthTokens,
        now: datetime,
    ) -> StoredOAuthTokens:
        auth_spec = extension.manifest.auth
        if auth_spec is None or not tokens.refresh_token:
            raise ValidationError("Cannot refresh OAuth tokens without a refresh token.")

        creds = self._credentials_resolver(auth_spec.provider)
        if creds is None:
            raise ValidationError(
                f"OAuth provider '{auth_spec.provider}' is not configured on this server."
            )

        client_id, client_secret = creds
        endpoints = auth_spec.resolved_endpoints()
        form_data = {
            "grant_type": "refresh_token",
            "refresh_token": tokens.refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        }
        payload = await self._post_token_endpoint(endpoints.token_url, form_data)
        return _parse_token_response(payload, now=now, fallback_refresh_token=tokens.refresh_token)

    async def _post_token_endpoint(
        self,
        token_url: str,
        form_data: dict[str, str],
    ) -> dict[str, object]:
        headers = {"Accept": "application/json"}
        if self._http_client is not None:
            response = await self._http_client.post(token_url, data=form_data, headers=headers)
        else:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(token_url, data=form_data, headers=headers)

        if response.status_code >= 400:
            raise ValidationError(f"OAuth token request failed with HTTP {response.status_code}.")
        raw = response.json()
        if not isinstance(raw, dict):
            raise ValidationError("OAuth token endpoint returned an unexpected response.")
        return {str(k): v for k, v in raw.items()}


def _parse_token_response(
    payload: dict[str, object],
    *,
    now: datetime,
    fallback_refresh_token: str | None = None,
) -> StoredOAuthTokens:
    access_token = payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise ValidationError("OAuth response did not include an access_token.")

    raw_refresh = payload.get("refresh_token")
    refresh_token = (
        raw_refresh if isinstance(raw_refresh, str) and raw_refresh else fallback_refresh_token
    )

    expires_at: datetime | None = None
    raw_expires = payload.get("expires_in")
    if isinstance(raw_expires, (int, float)) and raw_expires > 0:
        expires_at = now + timedelta(seconds=int(raw_expires))

    raw_type = payload.get("token_type")
    token_type = raw_type if isinstance(raw_type, str) and raw_type else "Bearer"
    raw_scope = payload.get("scope")
    scope = raw_scope if isinstance(raw_scope, str) else None

    return StoredOAuthTokens(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        token_type=token_type,
        scope=scope,
    )
