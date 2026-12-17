import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from ai_companion.domain.sdk import (
    ExtensionContext,
    KpiWidget,
    RecordInput,
    WorldStateSlice,
    agent_tool,
    format_http_error,
    summarize,
    sync,
    widget,
    widget_action,
)

TASKS_API = "https://tasks.googleapis.com/tasks/v1"


def _parse_task_dt(raw: str | None, fallback: datetime) -> datetime:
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


def _format_task_dict(
    *,
    external_id: str,
    payload: dict[str, object],
) -> dict[str, object]:
    due = str(payload.get("due") or "")
    return {
        "id": external_id,
        "google_id": str(payload.get("google_id") or external_id),
        "list_id": str(payload.get("list_id") or "@default"),
        "list_title": str(payload.get("list_title") or "My Tasks"),
        "title": str(payload.get("title") or "Untitled"),
        "notes": str(payload.get("notes") or ""),
        "due_date": due[:10] if due else "",
        "completed": bool(payload.get("completed")),
        "source": str(payload.get("source") or "local"),
    }


@sync
async def sync_google_tasks(ctx: ExtensionContext, now: datetime) -> None:
    token = await ctx.oauth.access_token()
    if token is None:
        return

    headers = {"Authorization": f"Bearer {token}"}
    lists_res = await ctx.http.get(f"{TASKS_API}/users/@me/lists", headers=headers)
    if lists_res.status_code >= 400:
        raise RuntimeError(format_http_error("Google Tasks sync failed", lists_res))

    lists_body = lists_res.json()
    raw_lists = lists_body.get("items") if isinstance(lists_body, dict) else []
    task_lists = raw_lists if isinstance(raw_lists, list) else []

    list_records: list[RecordInput] = []
    task_records: list[RecordInput] = []

    for tl in task_lists[:10]:
        if not isinstance(tl, dict) or not isinstance(tl.get("id"), str):
            continue
        list_id = str(tl["id"])
        list_title = str(tl.get("title") or "My Tasks")
        list_records.append(
            RecordInput(
                record_type="task_list",
                external_id=f"list:{list_id}",
                occurred_at=now,
                payload={"list_id": list_id, "title": list_title},
            )
        )

        items_res = await ctx.http.get(
            f"{TASKS_API}/lists/{quote(list_id, safe='')}/tasks",
            headers=headers,
            params={"showCompleted": "true", "maxResults": "50"},
        )
        if items_res.status_code >= 400:
            continue
        items_body = items_res.json()
        raw_items = items_body.get("items") if isinstance(items_body, dict) else []
        if not isinstance(raw_items, list):
            continue
        for item in raw_items:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            raw_due = item.get("due") if isinstance(item.get("due"), str) else ""
            updated = item.get("updated") if isinstance(item.get("updated"), str) else ""
            google_id = str(item["id"])
            task_records.append(
                RecordInput(
                    record_type="task",
                    external_id=f"{list_id}:{google_id}",
                    occurred_at=_parse_task_dt(raw_due or updated, now),
                    payload={
                        "google_id": google_id,
                        "list_id": list_id,
                        "list_title": list_title,
                        "title": title,
                        "notes": str(item.get("notes") or ""),
                        "due": raw_due,
                        "completed": item.get("status") == "completed",
                        "source": "google",
                    },
                )
            )

    await ctx.records.replace_type("task_list", list_records)
    existing_tasks = await ctx.records.query(record_type="task", limit=500)
    prev_open_ids = {
        row.external_id for row in existing_tasks if not bool(row.payload.get("completed"))
    }
    local_tasks = [
        RecordInput(
            record_type="task",
            external_id=row.external_id,
            occurred_at=row.occurred_at,
            payload=dict(row.payload),
        )
        for row in existing_tasks
        if str(row.payload.get("source") or "local") == "local"
    ]
    await ctx.records.replace_type("task", task_records + local_tasks)

    for task_rec in task_records:
        if task_rec.external_id in prev_open_ids and bool(task_rec.payload.get("completed")):
            await ctx.events.emit(
                "task_completed",
                {
                    "task_id": task_rec.external_id,
                    "title": str(task_rec.payload.get("title") or "Untitled"),
                    "list_title": str(task_rec.payload.get("list_title") or "My Tasks"),
                    "completed_at": now.isoformat(),
                    "source": "google_sync",
                },
            )


@summarize
async def summarize_tasks(ctx: ExtensionContext, now: datetime) -> WorldStateSlice:
    rows = await ctx.records.query(record_type="task", limit=80)
    open_tasks = [r for r in rows if not bool(r.payload.get("completed"))]
    today_str = now.strftime("%Y-%m-%d")
    due_today = [
        r
        for r in open_tasks
        if isinstance(r.payload.get("due"), str)
        and str(r.payload.get("due"))[:10]
        and str(r.payload.get("due"))[:10] <= today_str
    ]
    if due_today:
        await ctx.companion.set_state("google_tasks:due_today")

    if not open_tasks:
        return WorldStateSlice(
            summary="No open tasks in Google Tasks.",
            metrics={"open_count": 0, "due_today_count": 0},
        )

    preview = [f"- {r.payload.get('title', 'Untitled')}" for r in open_tasks[:6]]
    return WorldStateSlice(
        summary=(
            f"{len(open_tasks)} open task(s) ({len(due_today)} due today or overdue):\n"
            + "\n".join(preview)
        ),
        metrics={"open_count": len(open_tasks), "due_today_count": len(due_today)},
    )


@widget("google_tasks.list")
async def tasks_list_widget(
    ctx: ExtensionContext,
    config: dict[str, object],
    now: datetime,
) -> dict[str, object]:
    _ = config
    list_rows = await ctx.records.query(record_type="task_list", limit=20)
    task_rows = await ctx.records.query(record_type="task", limit=100)

    lists = [
        {
            "id": str(r.payload.get("list_id") or "@default"),
            "title": str(r.payload.get("title") or "My Tasks"),
        }
        for r in list_rows
    ]
    if not lists:
        lists = [{"id": "@default", "title": "My Tasks"}]

    tasks = [_format_task_dict(external_id=r.external_id, payload=r.payload) for r in task_rows]
    tasks.sort(key=lambda t: (bool(t["completed"]), str(t["due_date"] or "9999-99-99")))

    return {
        "today": now.strftime("%Y-%m-%d"),
        "oauth_connected": await ctx.oauth.is_connected(),
        "lists": lists,
        "tasks": tasks,
    }


@widget("google_tasks.today")
async def tasks_kpi_widget(
    ctx: ExtensionContext,
    config: dict[str, object],
    now: datetime,
) -> KpiWidget:
    _ = config
    rows = await ctx.records.query(record_type="task", limit=100)
    open_tasks = [r for r in rows if not bool(r.payload.get("completed"))]
    today_str = now.strftime("%Y-%m-%d")
    due_today = sum(
        1
        for r in open_tasks
        if isinstance(r.payload.get("due"), str)
        and str(r.payload.get("due"))[:10]
        and str(r.payload.get("due"))[:10] <= today_str
    )
    return KpiWidget(
        value=str(len(open_tasks)),
        label="Open tasks",
        delta=f"{due_today} due today" if due_today > 0 else "On track",
        delta_tone="warm" if due_today > 0 else "positive",
    )


async def _create_task_impl(
    ctx: ExtensionContext,
    *,
    title: str,
    list_id: str,
    due_date: str,
    notes: str,
    now: datetime,
) -> dict[str, object]:
    cleaned = title.strip()
    if not cleaned:
        raise ValueError("Task title cannot be empty.")

    target_list = list_id.strip() or "@default"
    due_rfc = f"{due_date.strip()}T00:00:00.000Z" if len(due_date.strip()) == 10 else ""
    google_id = f"local-{uuid.uuid4().hex[:12]}"
    external_id = f"{target_list}:{google_id}"
    source = "local"

    token = await ctx.oauth.access_token()
    if token is not None:
        body: dict[str, object] = {"title": cleaned}
        if notes.strip():
            body["notes"] = notes.strip()
        if due_rfc:
            body["due"] = due_rfc
        res = await ctx.http.post(
            f"{TASKS_API}/lists/{quote(target_list, safe='')}/tasks",
            headers={"Authorization": f"Bearer {token}"},
            json_body=body,
        )
        if res.status_code < 400:
            created = res.json()
            if isinstance(created, dict) and isinstance(created.get("id"), str):
                google_id = str(created["id"])
                external_id = f"{target_list}:{google_id}"
                source = "google"

    payload: dict[str, object] = {
        "google_id": google_id,
        "list_id": target_list,
        "list_title": "My Tasks",
        "title": cleaned,
        "notes": notes.strip(),
        "due": due_rfc,
        "completed": False,
        "source": source,
    }
    await ctx.records.upsert(
        RecordInput(
            record_type="task",
            external_id=external_id,
            occurred_at=_parse_task_dt(due_rfc, now),
            payload=payload,
        )
    )
    await ctx.events.emit(
        "task_created",
        {
            "task_id": external_id,
            "title": cleaned,
            "due_date": due_date.strip(),
            "list_id": target_list,
        },
    )
    return _format_task_dict(external_id=external_id, payload=payload)


@widget_action("create_task")
async def create_task_action(
    ctx: ExtensionContext,
    payload: dict[str, object],
    now: datetime,
) -> dict[str, object]:
    return await _create_task_impl(
        ctx,
        title=str(payload.get("title") or ""),
        list_id=str(payload.get("list_id") or "@default"),
        due_date=str(payload.get("due_date") or ""),
        notes=str(payload.get("notes") or ""),
        now=now,
    )


@widget_action("toggle_task")
async def toggle_task_action(
    ctx: ExtensionContext,
    payload: dict[str, object],
    now: datetime,
) -> dict[str, object]:
    external_id = str(payload.get("id") or "").strip()
    completed = bool(payload.get("completed"))
    rows = await ctx.records.query(record_type="task", limit=200)
    match = next((r for r in rows if r.external_id == external_id), None)
    if match is None:
        raise ValueError("Task not found.")

    list_id = str(match.payload.get("list_id") or "@default")
    google_id = str(match.payload.get("google_id") or external_id)
    source = str(match.payload.get("source") or "local")

    token = await ctx.oauth.access_token()
    if token is not None and source == "google":
        await ctx.http.patch(
            f"{TASKS_API}/lists/{quote(list_id, safe='')}/tasks/{quote(google_id, safe='')}",
            headers={"Authorization": f"Bearer {token}"},
            json_body={"status": "completed" if completed else "needsAction"},
        )

    was_completed = bool(match.payload.get("completed"))
    next_payload = dict(match.payload)
    next_payload["completed"] = completed
    await ctx.records.upsert(
        RecordInput(
            record_type="task",
            external_id=match.external_id,
            occurred_at=match.occurred_at or now,
            payload=next_payload,
        )
    )
    if completed and not was_completed:
        await ctx.events.emit(
            "task_completed",
            {
                "task_id": match.external_id,
                "title": str(next_payload.get("title") or "Untitled"),
                "list_title": str(next_payload.get("list_title") or "My Tasks"),
                "completed_at": now.isoformat(),
                "source": "widget_action",
            },
        )
    return _format_task_dict(external_id=match.external_id, payload=next_payload)


@widget_action("delete_task")
async def delete_task_action(
    ctx: ExtensionContext,
    payload: dict[str, object],
    now: datetime,
) -> dict[str, object]:
    _ = now
    external_id = str(payload.get("id") or "").strip()
    list_id = str(payload.get("list_id") or "@default")
    google_id = str(payload.get("google_id") or external_id)
    source = str(payload.get("source") or "local")

    token = await ctx.oauth.access_token()
    if token is not None and source == "google":
        await ctx.http.delete(
            f"{TASKS_API}/lists/{quote(list_id, safe='')}/tasks/{quote(google_id, safe='')}",
            headers={"Authorization": f"Bearer {token}"},
        )

    deleted = await ctx.records.delete(external_id)
    return {"deleted": deleted, "id": external_id}


@agent_tool
async def list_tasks(
    ctx: ExtensionContext,
    include_completed: bool = False,
) -> dict[str, object]:
    """List tasks from Google Tasks."""
    rows = await ctx.records.query(record_type="task", limit=100)
    tasks = [
        _format_task_dict(external_id=r.external_id, payload=r.payload)
        for r in rows
        if include_completed or not bool(r.payload.get("completed"))
    ]
    return {"summary": f"Found {len(tasks)} task(s).", "tasks": tasks}


@agent_tool
async def create_task(
    ctx: ExtensionContext,
    title: str,
    due_date: str = "",
    notes: str = "",
) -> dict[str, object]:
    """Create a task in Google Tasks (optional due_date as YYYY-MM-DD)."""
    task = await _create_task_impl(
        ctx,
        title=title,
        list_id="@default",
        due_date=due_date,
        notes=notes,
        now=ctx.now(),
    )
    return {"summary": f"Added task '{task['title']}'.", "task": task}


@agent_tool
async def complete_task(ctx: ExtensionContext, task_id: str) -> dict[str, object]:
    """Mark a Google Task as completed by its ID."""
    updated = await toggle_task_action(
        ctx,
        {"id": task_id.strip(), "completed": True},
        ctx.now(),
    )
    return {"summary": f"Completed task '{updated['title']}'.", "task": updated}
