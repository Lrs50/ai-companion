import json
from datetime import timedelta
from typing import Literal
from urllib.parse import quote

from ai_companion.domain.sdk import ExtensionContext, agent_tool, format_http_error

from .sheets_api import (
    BAL_RECORD_TYPE,
    SHEETS_API_BASE,
    TX_RECORD_TYPE,
    _append_values,
    _currency,
    _fetch_meta,
    _fetch_values,
    _float,
    _idx_to_col,
    _int,
    _load_profile,
    _put_values,
    _quote_tab,
    _resolve_sheet_id,
    _str,
)
from .sync_engine import _filter_period, _totals


@agent_tool(
    name="query_transactions",
    label="Query Finance Transactions",
    description="Search and filter synced entries by text, category, type, or recency.",
)
async def query_transactions(
    ctx: ExtensionContext,
    search: str = "",
    category: str = "",
    tx_type: Literal["all", "expense", "future", "income", "investment"] = "all",
    days: int = 30,
) -> dict[str, object]:
    since = ctx.now() - timedelta(days=max(1, days)) if days > 0 else None
    needle, cat_n = search.strip().lower(), category.strip().lower()
    out: list[dict[str, object]] = []
    for rec in await ctx.records.query(record_type=TX_RECORD_TYPE, since=since, limit=1000):
        t = _str(rec.payload.get("tx_type"), "expense")
        if tx_type != "all" and t != tx_type:
            continue
        cat = _str(rec.payload.get("category"))
        if cat_n and cat_n not in cat.lower():
            continue
        desc = _str(rec.payload.get("description"))
        if needle and needle not in f"{desc} {cat}".lower():
            continue
        out.append(
            {
                "date": _str(rec.payload.get("date")),
                "description": desc,
                "category": cat,
                "account": _str(rec.payload.get("account")),
                "tx_type": t,
                "signed_amount": _float(rec.payload.get("signed_amount")),
            }
        )
        if len(out) >= 30:
            break
    return {"count": len(out), "transactions": out}


@agent_tool(
    name="get_spending_summary",
    label="Get Spending Summary",
    description=(
        "Return income, expenses, future/credit spend, investments, "
        "free balance, and top categories."
    ),
)
async def get_spending_summary(
    ctx: ExtensionContext,
    period: Literal["this_month", "last_30_days", "all_time"] = "this_month",
) -> dict[str, object]:
    profile = await _load_profile(ctx)
    filtered = _filter_period(
        await ctx.records.query(record_type=TX_RECORD_TYPE, limit=1500), period, ctx.now()
    )
    inc, exp, fut, inv, free, by_cat = _totals(filtered)
    bal_snaps = _filter_period(
        await ctx.records.query(record_type=BAL_RECORD_TYPE, limit=50), period, ctx.now()
    )
    if bal_snaps:
        inc = round(sum(_float(b.payload.get("income")) for b in bal_snaps), 2)
        exp = round(sum(_float(b.payload.get("expense")) for b in bal_snaps), 2)
        inv = round(sum(_float(b.payload.get("invested")) for b in bal_snaps), 2)
        free = round(sum(_float(b.payload.get("free_balance")) for b in bal_snaps), 2)
    return {
        "period": period,
        "currency_symbol": _currency(ctx, profile),
        "income": inc,
        "expense": exp,
        "future": fut,
        "invested": inv,
        "free_balance": free,
        "by_category": [
            {"category": k, "amount": round(v, 2)}
            for k, v in sorted(by_cat.items(), key=lambda p: p[1], reverse=True)[:10]
        ],
    }


@agent_tool(
    name="create_tab",
    label="Create Sheet Tab",
    description=(
        "Create a new tab in the connected Google Sheet and optionally write row-1 column "
        "headers (comma-separated). Safe and additive; fails if the tab already exists."
    ),
)
async def create_tab(
    ctx: ExtensionContext,
    tab_name: str,
    headers: str = "",
    spreadsheet_url: str = "",
) -> dict[str, object]:
    token = await ctx.oauth.access_token()
    if not token:
        return {"error": "Google account is not connected for Finance Sheet yet."}
    profile = await _load_profile(ctx)
    sheet_id, _ = _resolve_sheet_id(ctx, profile, spreadsheet_url)
    if not sheet_id:
        return {"error": "No Google Sheet URL configured or provided."}
    clean_name = tab_name.strip()
    if not clean_name:
        return {"error": "Provide a non-empty tab_name."}

    _, tabs = await _fetch_meta(ctx, token, sheet_id)
    if any(_str(t.get("title")).lower() == clean_name.lower() for t in tabs):
        return {"error": f"Tab '{clean_name}' already exists."}

    url = f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}:batchUpdate"
    resp = await ctx.http.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json_body={"requests": [{"addSheet": {"properties": {"title": clean_name}}}]},
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(format_http_error("Google Sheets create tab failed", resp))

    header_list = [h.strip() for h in headers.split(",") if h.strip()]
    header_range = ""
    if header_list:
        header_range = f"A1:{_idx_to_col(len(header_list) - 1)}1"
        await _put_values(ctx, token, sheet_id, clean_name, header_range, [list(header_list)])

    return {
        "created": True,
        "tab_name": clean_name,
        "headers": header_list,
        "header_range": header_range,
    }


@agent_tool(
    name="read_cells",
    label="Read Sheet Cells",
    description=(
        "Read any A1 range on a specific tab (formatted values or raw formulas) when you need "
        "details beyond the compact inspect_sheet preview."
    ),
)
async def read_cells(
    ctx: ExtensionContext,
    tab_name: str,
    cell_range: str,
    value_render: Literal["FORMATTED_VALUE", "FORMULA"] = "FORMATTED_VALUE",
    spreadsheet_url: str = "",
) -> dict[str, object]:
    token = await ctx.oauth.access_token()
    if not token:
        return {"error": "Google account is not connected for Finance Sheet yet."}
    profile = await _load_profile(ctx)
    sheet_id, _ = _resolve_sheet_id(ctx, profile, spreadsheet_url)
    if not sheet_id:
        return {"error": "No Google Sheet URL configured or provided."}
    clean_tab = tab_name.strip()
    clean_range = cell_range.strip()
    if not clean_tab or not clean_range:
        return {"error": "Provide both tab_name and cell_range (e.g. 'A1:G20')."}

    rows = await _fetch_values(ctx, token, sheet_id, clean_tab, clean_range, value_render)
    return {
        "tab_name": clean_tab,
        "cell_range": clean_range,
        "row_count": len(rows),
        "rows": rows[:100],
    }


@agent_tool(
    name="write_cells",
    label="Write Sheet Cells",
    description=(
        "Write rows (values or formulas as a JSON 2D array in rows_json) to a tab/range. "
        "mode='append' safely inserts new rows. mode='overwrite' writes directly to empty cells "
        "but requires confirmed=True if the target range already has data or formulas."
    ),
)
async def write_cells(
    ctx: ExtensionContext,
    tab_name: str,
    cell_range: str,
    rows_json: str,
    mode: Literal["append", "overwrite"] = "append",
    confirmed: bool = False,
    spreadsheet_url: str = "",
) -> dict[str, object]:
    token = await ctx.oauth.access_token()
    if not token:
        return {"error": "Google account is not connected for Finance Sheet yet."}
    profile = await _load_profile(ctx)
    sheet_id, _ = _resolve_sheet_id(ctx, profile, spreadsheet_url)
    if not sheet_id:
        return {"error": "No Google Sheet URL configured or provided."}
    clean_tab = tab_name.strip()
    clean_range = cell_range.strip()
    if not clean_tab or not clean_range:
        return {"error": "Provide both tab_name and cell_range."}

    try:
        parsed_rows = json.loads(rows_json)
    except json.JSONDecodeError as exc:
        return {"error": f"rows_json must be valid JSON 2D array: {exc.msg}"}
    if not isinstance(parsed_rows, list) or not parsed_rows:
        return {"error": "rows_json must be a non-empty JSON 2D array of rows."}
    rows: list[list[object]] = []
    for item in parsed_rows:
        if not isinstance(item, list):
            return {"error": "Every item in rows_json must be a list of cell values."}
        rows.append(list(item))

    if mode == "append":
        updated = await _append_values(ctx, token, sheet_id, clean_tab, clean_range, rows)
        return {"written": True, "mode": "append", "updated_range": updated, "row_count": len(rows)}

    existing = await _fetch_values(ctx, token, sheet_id, clean_tab, clean_range, "FORMULA")
    non_empty = [r for r in existing if any(str(c).strip() for c in r)]
    if non_empty and not confirmed:
        return {
            "needs_confirmation": True,
            "tab_name": clean_tab,
            "cell_range": clean_range,
            "existing_row_count": len(non_empty),
            "existing_preview": non_empty[:5],
            "message": (
                f"Target {clean_tab}!{clean_range} already contains data/formulas. "
                "Show the user what will be overwritten and ask for explicit confirmation "
                "before calling write_cells again with confirmed=True."
            ),
        }

    await _put_values(ctx, token, sheet_id, clean_tab, clean_range, rows)
    return {
        "written": True,
        "mode": "overwrite",
        "updated_range": f"{clean_tab}!{clean_range}",
        "row_count": len(rows),
    }


@agent_tool(
    name="clear_or_delete",
    label="Clear Range or Delete Tab",
    description=(
        "Destructive action: clear a cell range or delete an entire tab. "
        "Always call with confirmed=False first to preview what will be removed, present it to "
        "the user, and only call with confirmed=True after the user explicitly confirms."
    ),
)
async def clear_or_delete(
    ctx: ExtensionContext,
    tab_name: str,
    cell_range: str = "",
    delete_tab: bool = False,
    confirmed: bool = False,
    spreadsheet_url: str = "",
) -> dict[str, object]:
    token = await ctx.oauth.access_token()
    if not token:
        return {"error": "Google account is not connected for Finance Sheet yet."}
    profile = await _load_profile(ctx)
    sheet_id, _ = _resolve_sheet_id(ctx, profile, spreadsheet_url)
    if not sheet_id:
        return {"error": "No Google Sheet URL configured or provided."}
    clean_tab = tab_name.strip()
    clean_range = cell_range.strip()
    if not clean_tab:
        return {"error": "Provide tab_name."}
    if not delete_tab and not clean_range:
        return {"error": "Provide cell_range to clear, or set delete_tab=True to delete the tab."}

    _, tabs = await _fetch_meta(ctx, token, sheet_id)
    target = next((t for t in tabs if _str(t.get("title")).lower() == clean_tab.lower()), None)
    if target is None:
        return {"error": f"Tab '{clean_tab}' was not found."}
    actual_title = _str(target.get("title"))
    target_gid = _int(target.get("gid"))

    if not confirmed:
        preview_range = "A1:Z20" if delete_tab else clean_range
        existing = await _fetch_values(ctx, token, sheet_id, actual_title, preview_range, "FORMULA")
        non_empty = [r for r in existing if any(str(c).strip() for c in r)]
        action = (
            f"delete tab '{actual_title}'" if delete_tab else f"clear {actual_title}!{clean_range}"
        )
        return {
            "needs_confirmation": True,
            "action": action,
            "affected_row_count": len(non_empty),
            "preview": non_empty[:5],
            "message": (
                f"This will permanently {action}. Present this to the user and wait for "
                "explicit confirmation before calling clear_or_delete again with confirmed=True."
            ),
        }

    if delete_tab:
        url = f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}:batchUpdate"
        resp = await ctx.http.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            json_body={"requests": [{"deleteSheet": {"sheetId": target_gid}}]},
        )
        if resp.status_code not in (200, 201):
            raise RuntimeError(format_http_error("Google Sheets delete tab failed", resp))
        return {"deleted": True, "tab_name": actual_title}

    full = f"{_quote_tab(actual_title)}!{clean_range}"
    url = f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}/values/{quote(full, safe='')}:clear"
    resp = await ctx.http.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json_body={},
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(format_http_error("Google Sheets clear failed", resp))
    return {"cleared": True, "tab_name": actual_title, "cell_range": clean_range}
