import base64
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from urllib.parse import quote

from ai_companion.domain.sdk import (
    ExtensionContext,
    KpiWidget,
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

GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"


def _header_value(headers: list[object], name: str) -> str:
    target = name.lower()
    for entry in headers:
        if isinstance(entry, dict) and str(entry.get("name", "")).lower() == target:
            return str(entry.get("value", "")).strip()
    return ""


def _short_sender(raw_from: str) -> str:
    cleaned = raw_from.strip()
    if "<" in cleaned:
        name = cleaned.split("<", 1)[0].strip().strip('"')
        if name:
            return name
        return cleaned.split("<", 1)[1].rstrip(">").strip()
    return cleaned or "Unknown sender"


def _parse_mail_date(raw_date: str, fallback: datetime) -> datetime:
    if not raw_date:
        return fallback
    try:
        parsed = parsedate_to_datetime(raw_date)
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    except Exception:
        return fallback


def _decode_body_part(payload: dict[str, object]) -> str:
    body = payload.get("body")
    if isinstance(body, dict) and isinstance(body.get("data"), str):
        raw = str(body["data"])
        padding = "=" * (-len(raw) % 4)
        try:
            return base64.urlsafe_b64decode(raw + padding).decode("utf-8", errors="replace")
        except Exception:
            return ""
    parts = payload.get("parts")
    if isinstance(parts, list):
        for mime_pref in ("text/plain", "text/html"):
            for part in parts:
                if isinstance(part, dict) and part.get("mimeType") == mime_pref:
                    text = _decode_body_part(part)
                    if text.strip():
                        return text
        for part in parts:
            if isinstance(part, dict):
                text = _decode_body_part(part)
                if text.strip():
                    return text
    return ""


def _format_age(occurred_at: datetime, now: datetime) -> str:
    delta_secs = max(0, int((now - occurred_at).total_seconds()))
    if delta_secs < 3600:
        return f"{max(1, delta_secs // 60)}m"
    if delta_secs < 86400:
        return f"{delta_secs // 3600}h"
    return occurred_at.strftime("%b %d")


@sync
async def sync_gmail(ctx: ExtensionContext, now: datetime) -> None:
    token = await ctx.oauth.access_token()
    if token is None:
        return

    raw_query = ctx.config.get("inbox_query")
    query = raw_query.strip() if isinstance(raw_query, str) and raw_query.strip() else "in:inbox"
    headers = {"Authorization": f"Bearer {token}"}
    list_res = await ctx.http.get(
        f"{GMAIL_API}/messages",
        headers=headers,
        params={"q": query, "maxResults": "20"},
    )
    if list_res.status_code >= 400:
        raise RuntimeError(format_http_error("Gmail sync failed", list_res))

    list_body = list_res.json()
    if not isinstance(list_body, dict):
        return
    messages = list_body.get("messages")
    if not isinstance(messages, list):
        await ctx.records.replace_type("email", [])
        return

    records: list[RecordInput] = []
    for stub in messages[:20]:
        if not isinstance(stub, dict) or not isinstance(stub.get("id"), str):
            continue
        msg_id = str(stub["id"])
        msg_res = await ctx.http.get(
            f"{GMAIL_API}/messages/{quote(msg_id, safe='')}",
            headers=headers,
            params={"format": "metadata"},
        )
        if msg_res.status_code >= 400:
            continue
        detail = msg_res.json()
        if not isinstance(detail, dict):
            continue
        payload = detail.get("payload")
        raw_headers = payload.get("headers") if isinstance(payload, dict) else []
        header_list = raw_headers if isinstance(raw_headers, list) else []
        labels_raw = detail.get("labelIds")
        labels = [str(lbl) for lbl in labels_raw] if isinstance(labels_raw, list) else []
        subject = _header_value(header_list, "Subject") or "(No subject)"
        sender = _short_sender(_header_value(header_list, "From"))
        sent_at = _parse_mail_date(_header_value(header_list, "Date"), now)
        thread_id = str(detail.get("threadId") or msg_id)

        records.append(
            RecordInput(
                record_type="email",
                external_id=msg_id,
                occurred_at=sent_at,
                payload={
                    "subject": subject,
                    "sender": sender,
                    "snippet": str(detail.get("snippet") or ""),
                    "thread_id": thread_id,
                    "unread": "UNREAD" in labels,
                    "starred": "STARRED" in labels,
                    "primary": "CATEGORY_PERSONAL" in labels or "INBOX" in labels,
                    "href": f"https://mail.google.com/mail/u/0/#inbox/{thread_id}",
                },
            )
        )

    existing_rows = await ctx.records.query(record_type="email", limit=100)
    existing_ids = {row.external_id for row in existing_rows}
    await ctx.records.replace_type("email", records)

    if existing_ids:
        new_unread = [
            rec
            for rec in records
            if rec.external_id not in existing_ids and bool(rec.payload.get("unread"))
        ]
        for rec in new_unread[:5]:
            await ctx.events.emit(
                "email_received",
                {
                    "message_id": rec.external_id,
                    "sender": str(rec.payload.get("sender") or ""),
                    "subject": str(rec.payload.get("subject") or ""),
                    "snippet": str(rec.payload.get("snippet") or "")[:200],
                    "received_at": rec.occurred_at.isoformat(),
                },
            )


@summarize
async def summarize_gmail(ctx: ExtensionContext, now: datetime) -> WorldStateSlice:
    _ = now
    emails = await ctx.records.query(record_type="email", limit=30, order="desc")
    emails.sort(key=lambda r: r.occurred_at, reverse=True)
    unread = [e for e in emails if bool(e.payload.get("unread"))]
    if not unread:
        return WorldStateSlice(
            summary="Gmail inbox has no unread messages.",
            metrics={"unread_count": 0, "total_synced": len(emails)},
        )

    await ctx.companion.set_state("gmail:unread")
    lines = [
        f"- {e.payload.get('sender', 'Unknown')}: {e.payload.get('subject', '(No subject)')}"
        for e in unread[:5]
    ]
    return WorldStateSlice(
        summary=f"{len(unread)} unread email(s) in Gmail:\n" + "\n".join(lines),
        metrics={"unread_count": len(unread), "total_synced": len(emails)},
    )


@widget("gmail.inbox")
async def inbox_widget(
    ctx: ExtensionContext,
    config: dict[str, object],
    now: datetime,
) -> ListWidget:
    if not await ctx.oauth.is_connected():
        return ListWidget(
            items=[],
            empty_message="Connect Google in Extensions & Cards to view your inbox.",
        )

    filter_mode = str(config.get("filter") or "Unread")
    emails = await ctx.records.query(record_type="email", limit=30, order="desc")
    emails.sort(key=lambda r: r.occurred_at, reverse=True)

    if filter_mode == "Unread":
        filtered = [e for e in emails if bool(e.payload.get("unread"))]
    elif filter_mode == "Starred":
        filtered = [e for e in emails if bool(e.payload.get("starred"))]
    else:
        filtered = emails

    items = [
        ListItem(
            id=e.external_id,
            title=str(e.payload.get("subject") or "(No subject)"),
            subtitle=str(e.payload.get("sender") or "Unknown sender"),
            badge="Unread" if bool(e.payload.get("unread")) else None,
            badge_tone="warm" if bool(e.payload.get("unread")) else "neutral",
            meta=_format_age(e.occurred_at, now),
            href=str(e.payload.get("href") or ""),
        )
        for e in filtered[:8]
    ]
    return ListWidget(
        items=items,
        empty_message=f"No {filter_mode.lower()} emails right now.",
    )


@widget("gmail.unread")
async def unread_kpi_widget(
    ctx: ExtensionContext,
    config: dict[str, object],
    now: datetime,
) -> KpiWidget:
    _ = (config, now)
    if not await ctx.oauth.is_connected():
        return KpiWidget(
            value="—",
            label="Connect Google to sync Gmail",
            delta="Offline",
            delta_tone="neutral",
        )

    emails = await ctx.records.query(record_type="email", limit=50, order="desc")
    unread_count = sum(1 for e in emails if bool(e.payload.get("unread")))
    return KpiWidget(
        value=str(unread_count),
        label="Unread in inbox",
        delta="All clear" if unread_count == 0 else "Needs review",
        delta_tone="positive" if unread_count == 0 else "warm",
    )


@agent_tool
async def search_emails(
    ctx: ExtensionContext,
    query: str,
    limit: int = 8,
) -> dict[str, object]:
    """Search the user's Gmail messages using a Gmail search query (e.g. 'from:alex is:unread')."""
    token = await ctx.oauth.access_token()
    if token is None:
        return {"summary": "Gmail is not connected yet.", "emails": []}

    clamped = max(1, min(limit, 15))
    headers = {"Authorization": f"Bearer {token}"}
    res = await ctx.http.get(
        f"{GMAIL_API}/messages",
        headers=headers,
        params={"q": query.strip(), "maxResults": str(clamped)},
    )
    if res.status_code >= 400:
        return {"summary": f"Gmail search failed (HTTP {res.status_code}).", "emails": []}

    body = res.json()
    raw_msgs = body.get("messages") if isinstance(body, dict) else []
    stubs = raw_msgs if isinstance(raw_msgs, list) else []

    results: list[dict[str, object]] = []
    for stub in stubs[:clamped]:
        if not isinstance(stub, dict) or not isinstance(stub.get("id"), str):
            continue
        msg_id = str(stub["id"])
        detail_res = await ctx.http.get(
            f"{GMAIL_API}/messages/{quote(msg_id, safe='')}",
            headers=headers,
            params={"format": "metadata"},
        )
        detail = detail_res.json() if detail_res.status_code < 400 else None
        if not isinstance(detail, dict):
            continue
        payload = detail.get("payload")
        raw_headers = payload.get("headers") if isinstance(payload, dict) else None
        header_list: list[object] = raw_headers if isinstance(raw_headers, list) else []
        results.append(
            {
                "id": msg_id,
                "from": _short_sender(_header_value(header_list, "From")),
                "subject": _header_value(header_list, "Subject") or "(No subject)",
                "date": _header_value(header_list, "Date"),
                "snippet": str(detail.get("snippet") or ""),
            }
        )

    return {
        "summary": f"Found {len(results)} matching email(s) for '{query}'.",
        "emails": results,
    }


@agent_tool
async def read_email(ctx: ExtensionContext, message_id: str) -> dict[str, object]:
    """Read the full text content of a specific Gmail message by ID."""
    token = await ctx.oauth.access_token()
    if token is None:
        return {"summary": "Gmail is not connected yet."}

    res = await ctx.http.get(
        f"{GMAIL_API}/messages/{quote(message_id.strip(), safe='')}",
        headers={"Authorization": f"Bearer {token}"},
        params={"format": "full"},
    )
    if res.status_code >= 400:
        return {"summary": f"Could not load email '{message_id}' (HTTP {res.status_code})."}

    detail = res.json()
    if not isinstance(detail, dict):
        return {"summary": "Unexpected response from Gmail."}
    payload = detail.get("payload")
    raw_headers = payload.get("headers") if isinstance(payload, dict) else None
    header_list: list[object] = raw_headers if isinstance(raw_headers, list) else []
    body_text = _decode_body_part(payload) if isinstance(payload, dict) else ""
    subject = _header_value(header_list, "Subject") or "(No subject)"
    sender = _short_sender(_header_value(header_list, "From"))

    return {
        "summary": f"Loaded email '{subject}' from {sender}.",
        "id": message_id,
        "from": sender,
        "subject": subject,
        "date": _header_value(header_list, "Date"),
        "body": body_text[:4000],
    }


@agent_tool
async def create_email_draft(
    ctx: ExtensionContext,
    to: str,
    subject: str,
    body: str,
) -> dict[str, object]:
    """Create a Gmail draft (never sends automatically) so the user can review and send."""
    token = await ctx.oauth.access_token()
    if token is None:
        return {"summary": "Gmail is not connected yet."}

    msg = EmailMessage()
    msg["To"] = to.strip()
    msg["Subject"] = subject.strip()
    msg.set_content(body)
    encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    res = await ctx.http.post(
        f"{GMAIL_API}/drafts",
        headers={"Authorization": f"Bearer {token}"},
        json_body={"message": {"raw": encoded}},
    )
    if res.status_code >= 400:
        return {"summary": f"Failed to create Gmail draft (HTTP {res.status_code})."}

    created = res.json()
    draft_id = str(created.get("id", "")) if isinstance(created, dict) else ""
    return {
        "summary": f"Saved Gmail draft to {to.strip()} with subject '{subject.strip()}'.",
        "draft_id": draft_id,
        "to": to.strip(),
        "subject": subject.strip(),
    }
