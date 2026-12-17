from datetime import UTC, datetime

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

YOUTUBE_API = "https://www.googleapis.com/youtube/v3"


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


def _playlist_id(ctx: ExtensionContext) -> str:
    raw = ctx.config.get("playlist_id")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return "LL"


@sync
async def sync_youtube(ctx: ExtensionContext, now: datetime) -> None:
    token = await ctx.oauth.access_token()
    if token is None:
        return

    headers = {"Authorization": f"Bearer {token}"}
    pl_id = _playlist_id(ctx)
    res = await ctx.http.get(
        f"{YOUTUBE_API}/playlistItems",
        headers=headers,
        params={
            "part": "snippet",
            "playlistId": pl_id,
            "maxResults": "20",
        },
    )
    if res.status_code >= 400:
        raise RuntimeError(format_http_error("YouTube sync failed", res))

    body = res.json()
    raw_items = body.get("items") if isinstance(body, dict) else []
    if not isinstance(raw_items, list):
        await ctx.records.replace_type("video", [])
        return

    records: list[RecordInput] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        snippet = item.get("snippet")
        if not isinstance(snippet, dict):
            continue
        resource = snippet.get("resourceId")
        video_id = (
            str(resource.get("videoId"))
            if isinstance(resource, dict) and isinstance(resource.get("videoId"), str)
            else ""
        )
        if not video_id:
            continue
        title = str(snippet.get("title") or "Untitled video")
        if title in {"Deleted video", "Private video"}:
            continue
        channel = str(
            snippet.get("videoOwnerChannelTitle") or snippet.get("channelTitle") or "YouTube"
        )
        raw_published = snippet.get("publishedAt")
        published = raw_published if isinstance(raw_published, str) else None
        records.append(
            RecordInput(
                record_type="video",
                external_id=video_id,
                occurred_at=_parse_iso(published, now),
                payload={
                    "title": title,
                    "channel": channel,
                    "playlist_id": pl_id,
                    "href": f"https://www.youtube.com/watch?v={video_id}",
                },
            )
        )

    await ctx.records.replace_type("video", records)


@summarize
async def summarize_youtube(ctx: ExtensionContext, now: datetime) -> WorldStateSlice:
    _ = now
    videos = await ctx.records.query(record_type="video", limit=20, order="desc")
    videos.sort(key=lambda r: r.occurred_at, reverse=True)
    if not videos:
        return WorldStateSlice(
            summary="No YouTube videos synced yet.",
            metrics={"video_count": 0},
        )
    lines = [
        f"- {v.payload.get('title', 'Untitled')} ({v.payload.get('channel', 'YouTube')})"
        for v in videos[:4]
    ]
    return WorldStateSlice(
        summary="Recent YouTube playlist videos:\n" + "\n".join(lines),
        metrics={"video_count": len(videos)},
    )


@widget("youtube.feed")
async def youtube_feed_widget(
    ctx: ExtensionContext,
    config: dict[str, object],
    now: datetime,
) -> ListWidget:
    _ = (config, now)
    if not await ctx.oauth.is_connected():
        return ListWidget(
            items=[],
            empty_message="Connect Google in Extensions & Cards to load your YouTube playlist.",
        )

    videos = await ctx.records.query(record_type="video", limit=20, order="desc")
    videos.sort(key=lambda r: r.occurred_at, reverse=True)
    items = [
        ListItem(
            id=v.external_id,
            title=str(v.payload.get("title") or "Untitled"),
            subtitle=str(v.payload.get("channel") or "YouTube"),
            meta=v.occurred_at.strftime("%b %d"),
            href=str(v.payload.get("href") or ""),
        )
        for v in videos[:8]
    ]
    return ListWidget(items=items, empty_message="No videos found in this playlist yet.")


@agent_tool
async def list_youtube_playlists(ctx: ExtensionContext) -> dict[str, object]:
    """List the user's YouTube playlists."""
    token = await ctx.oauth.access_token()
    if token is None:
        return {"summary": "YouTube is not connected yet.", "playlists": []}

    res = await ctx.http.get(
        f"{YOUTUBE_API}/playlists",
        headers={"Authorization": f"Bearer {token}"},
        params={"part": "snippet,contentDetails", "mine": "true", "maxResults": "20"},
    )
    if res.status_code >= 400:
        return {"summary": f"Could not list playlists (HTTP {res.status_code}).", "playlists": []}

    body = res.json()
    raw_items = body.get("items") if isinstance(body, dict) else []
    playlists = []
    for item in raw_items if isinstance(raw_items, list) else []:
        if not isinstance(item, dict):
            continue
        snippet = item.get("snippet")
        details = item.get("contentDetails")
        playlists.append(
            {
                "id": str(item.get("id", "")),
                "title": str(snippet.get("title", "")) if isinstance(snippet, dict) else "",
                "item_count": (
                    int(details.get("itemCount", 0))
                    if isinstance(details, dict) and isinstance(details.get("itemCount"), int)
                    else 0
                ),
            }
        )
    return {"summary": f"Found {len(playlists)} YouTube playlist(s).", "playlists": playlists}


@agent_tool
async def search_youtube(
    ctx: ExtensionContext,
    query: str,
    limit: int = 5,
) -> dict[str, object]:
    """Search YouTube videos by topic or title."""
    token = await ctx.oauth.access_token()
    if token is None:
        return {"summary": "YouTube is not connected yet.", "videos": []}

    clamped = max(1, min(limit, 10))
    res = await ctx.http.get(
        f"{YOUTUBE_API}/search",
        headers={"Authorization": f"Bearer {token}"},
        params={
            "part": "snippet",
            "type": "video",
            "q": query.strip(),
            "maxResults": str(clamped),
        },
    )
    if res.status_code >= 400:
        return {"summary": f"YouTube search failed (HTTP {res.status_code}).", "videos": []}

    body = res.json()
    raw_items = body.get("items") if isinstance(body, dict) else []
    videos = []
    for item in raw_items if isinstance(raw_items, list) else []:
        if not isinstance(item, dict):
            continue
        id_obj = item.get("id")
        snippet = item.get("snippet")
        vid = str(id_obj.get("videoId", "")) if isinstance(id_obj, dict) else ""
        if not vid:
            continue
        videos.append(
            {
                "id": vid,
                "title": str(snippet.get("title", "")) if isinstance(snippet, dict) else "",
                "channel": (
                    str(snippet.get("channelTitle", "")) if isinstance(snippet, dict) else ""
                ),
                "href": f"https://www.youtube.com/watch?v={vid}",
            }
        )
    return {"summary": f"Found {len(videos)} YouTube video(s) for '{query}'.", "videos": videos}
