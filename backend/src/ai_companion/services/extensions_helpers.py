from pydantic import BaseModel

from ai_companion.domain.extensions import (
    LoadedExtension,
    SecretCipher,
    UserExtensionRowData,
    UserExtensionState,
)
from ai_companion.domain.sdk import BreakdownWidget, ChartWidget, KpiWidget, ListWidget

_SYNC_ERROR_MESSAGE = "Could not sync right now. Try again in a moment."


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


def build_extension_capabilities(ext: LoadedExtension) -> list[str]:
    prefix = f"ext_{ext.manifest.id}_"
    capabilities: list[str] = []
    for tool in ext.tools:
        raw_name = tool.schema.name
        if raw_name.startswith(prefix):
            raw_name = raw_name[len(prefix) :]
        label = raw_name.replace("_", " ").strip()
        if label:
            capabilities.append(label[0].upper() + label[1:])
    return capabilities
