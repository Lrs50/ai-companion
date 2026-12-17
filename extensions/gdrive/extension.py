from datetime import UTC, datetime
from urllib.parse import quote

from ai_companion.domain.sdk import (
    ExtensionContext,
    ListItem,
    ListWidget,
    RecordInput,
    WorldStateSlice,
    agent_tool,
    format_http_error,
    summarize,
    sync,
    widget,
)

DRIVE_API = "https://www.googleapis.com/drive/v3/files"

_MIME_LABELS: dict[str, str] = {
    "application/vnd.google-apps.document": "Doc",
    "application/vnd.google-apps.spreadsheet": "Sheet",
    "application/vnd.google-apps.presentation": "Slide",
    "application/pdf": "PDF",
}


def _parse_iso(raw: str | None, fallback: datetime) -> datetime:
    if not raw:
        return fallback
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = f"{cleaned[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(cleaned)
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    except ValueError:
        return fallback


def _file_badge(mime_type: str) -> str:
    return _MIME_LABELS.get(mime_type, "File")


@sync
async def sync_drive(ctx: ExtensionContext, now: datetime) -> None:
    token = await ctx.oauth.access_token()
    if token is None:
        return

    res = await ctx.http.get(
        DRIVE_API,
        headers={"Authorization": f"Bearer {token}"},
        params={
            "q": "trashed = false and mimeType != 'application/vnd.google-apps.folder'",
            "orderBy": "modifiedTime desc",
            "pageSize": "25",
            "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
        },
    )
    if res.status_code >= 400:
        raise RuntimeError(format_http_error("Google Drive sync failed", res))

    body = res.json()
    raw_files = body.get("files") if isinstance(body, dict) else []
    if not isinstance(raw_files, list):
        await ctx.records.replace_type("file", [])
        return

    records: list[RecordInput] = []
    for item in raw_files:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        mime = str(item.get("mimeType") or "")
        records.append(
            RecordInput(
                record_type="file",
                external_id=str(item["id"]),
                occurred_at=_parse_iso(
                    item.get("modifiedTime") if isinstance(item.get("modifiedTime"), str) else None,
                    now,
                ),
                payload={
                    "name": str(item.get("name") or "Untitled"),
                    "mime_type": mime,
                    "kind": _file_badge(mime),
                    "href": str(item.get("webViewLink") or ""),
                },
            )
        )

    await ctx.records.replace_type("file", records)


@summarize
async def summarize_drive(ctx: ExtensionContext, now: datetime) -> WorldStateSlice:
    _ = now
    files = await ctx.records.query(record_type="file", limit=25, order="desc")
    files.sort(key=lambda r: r.occurred_at, reverse=True)
    if not files:
        return WorldStateSlice(
            summary="No recent Google Drive files synced yet.",
            metrics={"recent_files_count": 0},
        )
    lines = [
        f"- [{f.payload.get('kind', 'File')}] {f.payload.get('name', 'Untitled')}"
        for f in files[:5]
    ]
    return WorldStateSlice(
        summary="Recently edited Google Drive files:\n" + "\n".join(lines),
        metrics={"recent_files_count": len(files)},
    )


@widget("gdrive.recent")
async def recent_files_widget(
    ctx: ExtensionContext,
    config: dict[str, object],
    now: datetime,
) -> ListWidget:
    _ = now
    if not await ctx.oauth.is_connected():
        return ListWidget(
            items=[],
            empty_message="Connect Google in Extensions & Cards to see recent Drive files.",
        )

    filter_mode = str(config.get("filter") or "All")
    files = await ctx.records.query(record_type="file", limit=30, order="desc")
    files.sort(key=lambda r: r.occurred_at, reverse=True)

    if filter_mode == "Docs":
        files = [f for f in files if f.payload.get("kind") == "Doc"]
    elif filter_mode == "Sheets":
        files = [f for f in files if f.payload.get("kind") == "Sheet"]
    elif filter_mode == "PDFs":
        files = [f for f in files if f.payload.get("kind") == "PDF"]

    items = [
        ListItem(
            id=f.external_id,
            title=str(f.payload.get("name") or "Untitled"),
            subtitle=f.occurred_at.strftime("Edited %b %d · %H:%M"),
            badge=str(f.payload.get("kind") or "File"),
            badge_tone="positive" if f.payload.get("kind") == "Sheet" else "neutral",
            href=str(f.payload.get("href") or ""),
        )
        for f in files[:8]
    ]
    return ListWidget(items=items, empty_message="No matching Drive files found.")


@agent_tool
async def search_drive_files(
    ctx: ExtensionContext,
    query: str,
    limit: int = 8,
) -> dict[str, object]:
    """Search Google Drive files by title or content keyword."""
    token = await ctx.oauth.access_token()
    if token is None:
        return {"summary": "Google Drive is not connected yet.", "files": []}

    escaped = query.strip().replace("'", "\\'")
    clamped = max(1, min(limit, 15))
    res = await ctx.http.get(
        DRIVE_API,
        headers={"Authorization": f"Bearer {token}"},
        params={
            "q": (
                f"trashed = false and (name contains '{escaped}' or fullText contains '{escaped}')"
            ),
            "orderBy": "modifiedTime desc",
            "pageSize": str(clamped),
            "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
        },
    )
    if res.status_code >= 400:
        return {"summary": f"Drive search failed (HTTP {res.status_code}).", "files": []}

    body = res.json()
    raw_files = body.get("files") if isinstance(body, dict) else []
    files = [
        {
            "id": str(f.get("id", "")),
            "name": str(f.get("name", "")),
            "kind": _file_badge(str(f.get("mimeType", ""))),
            "modified": str(f.get("modifiedTime", "")),
            "href": str(f.get("webViewLink", "")),
        }
        for f in (raw_files if isinstance(raw_files, list) else [])
        if isinstance(f, dict)
    ]
    return {"summary": f"Found {len(files)} Drive file(s) matching '{query}'.", "files": files}


@agent_tool
async def read_google_doc(ctx: ExtensionContext, file_id: str) -> dict[str, object]:
    """Read the plain-text content of a Google Doc or CSV of a Google Sheet by file ID."""
    token = await ctx.oauth.access_token()
    if token is None:
        return {"summary": "Google Drive is not connected yet."}

    encoded_id = quote(file_id.strip(), safe="")
    headers = {"Authorization": f"Bearer {token}"}
    meta_res = await ctx.http.get(
        f"{DRIVE_API}/{encoded_id}",
        headers=headers,
        params={"fields": "id,name,mimeType"},
    )
    if meta_res.status_code >= 400:
        return {
            "summary": (f"Could not inspect Drive file '{file_id}' (HTTP {meta_res.status_code}).")
        }

    meta = meta_res.json()
    if not isinstance(meta, dict):
        return {"summary": "Unexpected Drive metadata response."}

    mime = str(meta.get("mimeType") or "")
    name = str(meta.get("name") or file_id)
    export_mime = "text/csv" if mime == "application/vnd.google-apps.spreadsheet" else "text/plain"
    if mime.startswith("application/vnd.google-apps."):
        text_res = await ctx.http.get(
            f"{DRIVE_API}/{encoded_id}/export",
            headers=headers,
            params={"mimeType": export_mime},
        )
    else:
        text_res = await ctx.http.get(
            f"{DRIVE_API}/{encoded_id}",
            headers=headers,
            params={"alt": "media"},
        )

    if text_res.status_code >= 400:
        return {"summary": f"Could not read '{name}' (HTTP {text_res.status_code})."}

    return {
        "summary": f"Read '{name}' ({len(text_res.text)} chars).",
        "id": file_id,
        "name": name,
        "content": text_res.text[:6000],
    }
