import uuid
from datetime import UTC, datetime, timedelta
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
    widget_action,
)

GOOGLE_CALENDAR_API = "https://www.googleapis.com/calendar/v3/calendars"


def _parse_event_datetime(raw: str) -> datetime:
    cleaned = raw.strip()
    if len(cleaned) == 10 and cleaned[4] == "-" and cleaned[7] == "-":
        return datetime.fromisoformat(f"{cleaned}T00:00:00+00:00")
    if cleaned.endswith("Z"):
        cleaned = f"{cleaned[:-1]}+00:00"
    parsed = datetime.fromisoformat(cleaned)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _calendar_id(ctx: ExtensionContext) -> str:
    raw = ctx.config.get("default_calendar_id")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return "primary"


def _format_event_subtitle(occurred_at: datetime, all_day: bool) -> str:
    if all_day:
        return occurred_at.strftime("%a, %b %d · All day")
    return occurred_at.strftime("%a, %b %d · %H:%M")


def _extract_event_dict(
    *,
    external_id: str,
    occurred_at: datetime,
    payload: dict[str, object],
) -> dict[str, object]:
    raw_start = str(payload.get("start") or occurred_at.isoformat())
    return {
        "id": external_id,
        "title": str(payload.get("title") or "Untitled"),
        "start": raw_start,
        "end": str(payload.get("end") or ""),
        "date": raw_start[:10],
        "time": "" if bool(payload.get("all_day")) else occurred_at.strftime("%H:%M"),
        "all_day": bool(payload.get("all_day")),
        "source": str(payload.get("source") or "local"),
    }


@sync
async def sync_calendar(ctx: ExtensionContext, now: datetime) -> None:
    token = await ctx.oauth.access_token()
    if token is None:
        return

    cal_id = quote(_calendar_id(ctx), safe="")
    res = await ctx.http.get(
        f"{GOOGLE_CALENDAR_API}/{cal_id}/events",
        headers={"Authorization": f"Bearer {token}"},
        params={
            "timeMin": (now - timedelta(days=14)).isoformat(),
            "timeMax": (now + timedelta(days=60)).isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": "100",
        },
    )
    if res.status_code >= 400:
        raise RuntimeError(format_http_error("Google Calendar sync failed", res))

    body = res.json()
    if not isinstance(body, dict):
        return
    raw_items = body.get("items")
    if not isinstance(raw_items, list):
        return

    records: list[RecordInput] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        start_obj = item.get("start")
        end_obj = item.get("end")
        if not isinstance(item_id, str) or not isinstance(start_obj, dict):
            continue
        raw_start = start_obj.get("dateTime") or start_obj.get("date")
        if not isinstance(raw_start, str) or not raw_start:
            continue
        all_day = "dateTime" not in start_obj
        raw_end = (
            (end_obj.get("dateTime") or end_obj.get("date")) if isinstance(end_obj, dict) else None
        )
        records.append(
            RecordInput(
                record_type="event",
                external_id=item_id,
                occurred_at=_parse_event_datetime(raw_start),
                payload={
                    "title": str(item.get("summary") or "Untitled"),
                    "start": raw_start,
                    "end": str(raw_end) if isinstance(raw_end, str) else "",
                    "all_day": all_day,
                    "source": "google",
                },
            )
        )

    existing_rows = await ctx.records.query(record_type="event", limit=200)
    existing_ids = {row.external_id for row in existing_rows}
    await ctx.records.upsert_many(records)

    if existing_ids:
        new_events = [rec for rec in records if rec.external_id not in existing_ids]
        for rec in new_events[:5]:
            await ctx.events.emit(
                "event_created",
                {
                    "event_id": rec.external_id,
                    "title": str(rec.payload.get("title") or "Untitled"),
                    "start": str(rec.payload.get("start") or ""),
                    "end": str(rec.payload.get("end") or ""),
                    "source": "google_sync",
                },
            )


@summarize
async def summarize_calendar(ctx: ExtensionContext, now: datetime) -> WorldStateSlice:
    events = await ctx.records.query(
        record_type="event",
        since=now - timedelta(minutes=15),
        until=now + timedelta(hours=24),
        limit=6,
    )
    if not events:
        return WorldStateSlice(
            summary="No events scheduled in the next 24 hours.",
            metrics={"count_24h": 0},
        )

    next_ev = events[0]
    mins_until = int((next_ev.occurred_at - now).total_seconds() // 60)
    if 0 <= mins_until <= 30:
        await ctx.companion.set_state("calendar:meeting_soon")

    lines = [
        f"- {ev.occurred_at.strftime('%H:%M')} {ev.payload.get('title', 'Untitled')}"
        for ev in events
    ]
    return WorldStateSlice(
        summary=f"{len(events)} event(s) in the next 24h:\n" + "\n".join(lines),
        metrics={"count_24h": len(events), "next_event_in_minutes": mins_until},
    )


@widget("calendar.upcoming")
async def upcoming_widget(
    ctx: ExtensionContext,
    config: dict[str, object],
    now: datetime,
) -> ListWidget:
    try:
        days_ahead = max(1, min(int(str(config.get("days_ahead", "7"))), 30))
    except ValueError:
        days_ahead = 7

    events = await ctx.records.query(
        record_type="event",
        since=now - timedelta(hours=1),
        until=now + timedelta(days=days_ahead),
        limit=10,
    )
    items: list[ListItem] = []
    today_str = now.strftime("%Y-%m-%d")
    for ev in events:
        all_day = bool(ev.payload.get("all_day"))
        mins_until = int((ev.occurred_at - now).total_seconds() // 60)
        badge: str | None = None
        badge_tone: str = "neutral"
        if 0 <= mins_until <= 60 and not all_day:
            badge = f"in {max(1, mins_until)}m"
            badge_tone = "warm"
        elif ev.occurred_at.strftime("%Y-%m-%d") == today_str:
            badge = "Today"
            badge_tone = "positive"

        source = str(ev.payload.get("source") or "local")
        items.append(
            ListItem(
                id=ev.external_id,
                title=str(ev.payload.get("title") or "Untitled"),
                subtitle=_format_event_subtitle(ev.occurred_at, all_day),
                badge=badge,
                badge_tone="warm"
                if badge_tone == "warm"
                else ("positive" if badge_tone == "positive" else "neutral"),
                meta="Google" if source == "google" else "Local",
            )
        )

    return ListWidget(
        items=items,
        empty_message="No upcoming events. Add one from Month View or ask Nebi.",
    )


@widget("calendar.month")
async def month_widget(
    ctx: ExtensionContext,
    config: dict[str, object],
    now: datetime,
) -> dict[str, object]:
    raw_month = config.get("month")
    month_str = (
        raw_month.strip()
        if isinstance(raw_month, str) and len(raw_month.strip()) == 7
        else now.strftime("%Y-%m")
    )
    try:
        month_start = datetime.fromisoformat(f"{month_str}-01T00:00:00+00:00")
    except ValueError:
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        month_str = month_start.strftime("%Y-%m")

    window_start = month_start - timedelta(days=7)
    window_end = month_start + timedelta(days=42)
    records = await ctx.records.query(
        record_type="event",
        since=window_start,
        until=window_end,
        limit=150,
    )
    return {
        "month": month_str,
        "today": now.strftime("%Y-%m-%d"),
        "oauth_connected": await ctx.oauth.is_connected(),
        "events": [
            _extract_event_dict(
                external_id=rec.external_id,
                occurred_at=rec.occurred_at,
                payload=rec.payload,
            )
            for rec in records
        ],
    }


async def _create_event_impl(
    ctx: ExtensionContext,
    *,
    title: str,
    start_dt: datetime,
    duration_minutes: int,
    all_day: bool,
) -> dict[str, object]:
    cleaned_title = title.strip()
    if not cleaned_title:
        raise ValueError("Event title cannot be empty.")

    end_dt = start_dt + timedelta(minutes=max(1, min(duration_minutes, 1440)))
    external_id = f"local-{uuid.uuid4().hex[:12]}"
    source = "local"

    token = await ctx.oauth.access_token()
    if token is not None:
        cal_id = quote(_calendar_id(ctx), safe="")
        google_body: dict[str, object] = {
            "summary": cleaned_title,
            "start": (
                {"date": start_dt.strftime("%Y-%m-%d")}
                if all_day
                else {"dateTime": start_dt.isoformat()}
            ),
            "end": (
                {"date": (start_dt + timedelta(days=1)).strftime("%Y-%m-%d")}
                if all_day
                else {"dateTime": end_dt.isoformat()}
            ),
        }
        res = await ctx.http.post(
            f"{GOOGLE_CALENDAR_API}/{cal_id}/events",
            headers={"Authorization": f"Bearer {token}"},
            json_body=google_body,
        )
        if res.status_code < 400:
            created = res.json()
            if isinstance(created, dict) and isinstance(created.get("id"), str):
                external_id = str(created["id"])
                source = "google"

    start_str = start_dt.strftime("%Y-%m-%d") if all_day else start_dt.isoformat()
    end_str = (start_dt + timedelta(days=1)).strftime("%Y-%m-%d") if all_day else end_dt.isoformat()
    payload: dict[str, object] = {
        "title": cleaned_title,
        "start": start_str,
        "end": end_str,
        "all_day": all_day,
        "source": source,
    }
    await ctx.records.upsert(
        RecordInput(
            record_type="event",
            external_id=external_id,
            occurred_at=start_dt,
            payload=payload,
        )
    )
    event_dict = _extract_event_dict(
        external_id=external_id,
        occurred_at=start_dt,
        payload=payload,
    )
    await ctx.events.emit(
        "event_created",
        {
            "event_id": external_id,
            "title": cleaned_title,
            "start": start_str,
            "end": end_str,
            "source": source,
        },
    )
    return event_dict


@widget_action("create_event")
async def create_event_action(
    ctx: ExtensionContext,
    payload: dict[str, object],
    now: datetime,
) -> dict[str, object]:
    _ = now
    title = str(payload.get("title", "")).strip()
    date_str = str(payload.get("date", "")).strip()
    time_str = str(payload.get("time", "")).strip()
    raw_duration = payload.get("duration_minutes", 60)
    duration = int(raw_duration) if isinstance(raw_duration, (int, float, str)) else 60

    if not date_str:
        raise ValueError("Date is required (YYYY-MM-DD).")

    all_day = not bool(time_str)
    raw_iso = date_str if all_day else f"{date_str}T{time_str}:00+00:00"
    start_dt = _parse_event_datetime(raw_iso)
    return await _create_event_impl(
        ctx,
        title=title,
        start_dt=start_dt,
        duration_minutes=duration,
        all_day=all_day,
    )


@widget_action("delete_event")
async def delete_event_action(
    ctx: ExtensionContext,
    payload: dict[str, object],
    now: datetime,
) -> dict[str, object]:
    _ = now
    event_id = str(payload.get("id", "")).strip()
    source = str(payload.get("source", "local")).strip()
    if not event_id:
        raise ValueError("Event id is required.")

    token = await ctx.oauth.access_token()
    if token is not None and source == "google":
        cal_id = quote(_calendar_id(ctx), safe="")
        encoded_id = quote(event_id, safe="")
        await ctx.http.delete(
            f"{GOOGLE_CALENDAR_API}/{cal_id}/events/{encoded_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

    deleted = await ctx.records.delete(event_id)
    if deleted:
        await ctx.events.emit("event_deleted", {"event_id": event_id, "source": source})
    return {"deleted": deleted, "id": event_id}


@agent_tool
async def list_calendar_events(
    ctx: ExtensionContext,
    days_ahead: int = 7,
) -> dict[str, object]:
    """List upcoming calendar events for the next N days."""
    now = ctx.now()
    clamped_days = max(1, min(days_ahead, 60))
    rows = await ctx.records.query(
        record_type="event",
        since=now - timedelta(hours=1),
        until=now + timedelta(days=clamped_days),
        limit=25,
    )
    events = [
        _extract_event_dict(external_id=r.external_id, occurred_at=r.occurred_at, payload=r.payload)
        for r in rows
    ]
    return {
        "summary": f"Found {len(events)} calendar event(s) in the next {clamped_days} day(s).",
        "events": events,
    }


@agent_tool
async def create_calendar_event(
    ctx: ExtensionContext,
    title: str,
    start_iso: str,
    duration_minutes: int = 60,
) -> dict[str, object]:
    """Create a calendar event using an ISO date or datetime string (e.g. 2026-12-16T15:00:00Z)."""
    all_day = len(start_iso.strip()) == 10
    start_dt = _parse_event_datetime(start_iso)
    event = await _create_event_impl(
        ctx,
        title=title,
        start_dt=start_dt,
        duration_minutes=duration_minutes,
        all_day=all_day,
    )
    return {
        "summary": f"Scheduled '{event['title']}' on {event['date']}.",
        "event": event,
    }


@agent_tool
async def delete_calendar_event(
    ctx: ExtensionContext,
    event_id: str,
    confirmed: bool = False,
) -> dict[str, object]:
    """Delete a calendar event by its ID. Requires confirmed=True after showing the preview."""
    clean_id = event_id.strip()
    if not clean_id:
        raise ValueError("Event id is required.")

    rows = await ctx.records.query(record_type="event", limit=200)
    match = next((row for row in rows if row.external_id == clean_id), None)
    if match is None:
        return {
            "summary": f"No calendar event found with ID '{clean_id}'.",
            "deleted": False,
        }

    preview = _extract_event_dict(
        external_id=match.external_id,
        occurred_at=match.occurred_at,
        payload=match.payload,
    )
    if not confirmed:
        return {
            "needs_confirmation": True,
            "summary": (
                f"Confirmation required before deleting '{preview['title']}' "
                f"on {preview['date']}. Ask the user to confirm, then retry with confirmed=True."
            ),
            "preview": preview,
        }

    source = str(match.payload.get("source", "local")).strip()
    token = await ctx.oauth.access_token()
    if token is not None and source == "google":
        cal_id = quote(_calendar_id(ctx), safe="")
        encoded_id = quote(clean_id, safe="")
        await ctx.http.delete(
            f"{GOOGLE_CALENDAR_API}/{cal_id}/events/{encoded_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

    deleted = await ctx.records.delete(clean_id)
    if deleted:
        await ctx.events.emit(
            "event_deleted",
            {
                "event_id": clean_id,
                "title": str(preview["title"]),
                "date": str(preview["date"]),
                "source": source,
            },
        )
    return {
        "summary": (
            f"Removed calendar event '{preview['title']}'."
            if deleted
            else f"No calendar event found with ID '{clean_id}'."
        ),
        "deleted": deleted,
    }
