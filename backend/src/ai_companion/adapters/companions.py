import json
import re
from pathlib import Path

from ai_companion.domain.companion import CompanionProfile, CompanionSummary

_SAFE_COMPANION_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _is_valid_companion_id(companion_id: str) -> bool:
    return bool(_SAFE_COMPANION_ID_RE.fullmatch(companion_id))


def _parse_manifest_object(path: Path) -> dict[str, object] | None:
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    parsed: dict[str, object] = {}
    for key, value in raw.items():
        if isinstance(key, str):
            parsed[key] = value
    return parsed


def _extract_companion_name(manifest: dict[str, object], fallback_id: str) -> str:
    raw_name = manifest.get("name")
    if isinstance(raw_name, str) and raw_name.strip():
        return raw_name.strip()
    return fallback_id.replace("_", " ").replace("-", " ").title()


class FileCompanionCatalog:
    def __init__(self, root_dir: Path) -> None:
        self._root_dir = root_dir.resolve()

    def list_companions(self) -> list[CompanionSummary]:
        if not self._root_dir.is_dir():
            return []

        summaries: list[CompanionSummary] = []
        for entry in self._root_dir.iterdir():
            if not entry.is_dir():
                continue
            companion_id = entry.name
            if not _is_valid_companion_id(companion_id):
                continue
            manifest_path = entry / "manifest.json"
            if not manifest_path.is_file():
                continue
            manifest = _parse_manifest_object(manifest_path)
            if manifest is None:
                continue
            summaries.append(
                CompanionSummary(
                    id=companion_id,
                    name=_extract_companion_name(manifest, companion_id),
                    asset_base_url=f"/api/companions/{companion_id}/assets",
                )
            )

        summaries.sort(key=lambda item: item.id)
        return summaries

    def get_companion(self, companion_id: str) -> CompanionProfile | None:
        if not _is_valid_companion_id(companion_id):
            return None

        companion_dir = (self._root_dir / companion_id).resolve()
        if not companion_dir.is_relative_to(self._root_dir) or not companion_dir.is_dir():
            return None

        manifest_path = companion_dir / "manifest.json"
        if not manifest_path.is_file():
            return None

        manifest = _parse_manifest_object(manifest_path)
        if manifest is None:
            return None

        personality_path = companion_dir / "personality.md"
        personality_md = ""
        if personality_path.is_file():
            try:
                personality_md = personality_path.read_text(encoding="utf-8")
            except OSError:
                personality_md = ""

        return CompanionProfile(
            id=companion_id,
            name=_extract_companion_name(manifest, companion_id),
            personality_md=personality_md,
            asset_base_url=f"/api/companions/{companion_id}/assets",
            manifest_json=manifest,
        )

    def resolve_asset_path(self, companion_id: str, relative_path: str) -> str | None:
        if not _is_valid_companion_id(companion_id):
            return None

        cleaned = relative_path.strip()
        if not cleaned or cleaned.startswith(("/", "\\")):
            return None

        rel_path = Path(cleaned)
        if rel_path.is_absolute():
            return None

        assets_root = (self._root_dir / companion_id / "assets").resolve()
        if not assets_root.is_relative_to(self._root_dir) or not assets_root.is_dir():
            return None

        candidate = (assets_root / rel_path).resolve()
        if not candidate.is_relative_to(assets_root) or not candidate.is_file():
            return None

        return candidate.as_posix()
