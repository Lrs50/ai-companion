import asyncio
import re
from typing import Literal
from urllib.parse import quote, urlencode

from ai_companion.domain.sdk import ExtensionContext, agent_tool, format_http_error

from .grid_parser import (
    _cell,
    _is_note_column,
    _parse_columns_spec,
    _resolve_source_bounds,
    _resolve_table_columns,
)
from .sheets_api import (
    LOG_RECORD_TYPE,
    SHEETS_API_BASE,
    TxType,
    _append_values,
    _build_sheet_url,
    _currency,
    _fetch_meta,
    _fetch_values,
    _fmt_money,
    _idx_to_col,
    _int,
    _load_profile,
    _make_tx,
    _norm,
    _parse_a1_range,
    _parse_amount,
    _parse_date,
    _parse_month_tab,
    _parse_sheet_url,
    _put_values,
    _quote_tab,
    _str,
    _str_list,
)
from .sync_engine import _profile_sources, _sync_from_map


@agent_tool(
    name="inspect_sheet",
    label="Inspect Finance Sheet",
    description="Read tab names and a compact grid preview of the user's Google Sheet.",
)
async def inspect_sheet(
    ctx: ExtensionContext, spreadsheet_url: str = "", tab_name: str = ""
) -> dict[str, object]:
    token = await ctx.oauth.access_token()
    if not token:
        return {"error": "Google account is not connected for Finance Sheet yet."}
    profile = await _load_profile(ctx)
    raw_url = (
        spreadsheet_url.strip()
        or _str(ctx.config.get("spreadsheet_url"))
        or (_str(profile.get("spreadsheet_url")) if profile else "")
    )
    sheet_id, gid = _parse_sheet_url(raw_url)
    if not sheet_id:
        return {"error": "Provide a Google Sheets URL to inspect."}

    title, tabs = await _fetch_meta(ctx, token, sheet_id)
    if not tabs:
        return {"error": "Spreadsheet has no visible tabs."}
    chosen = next(
        (
            t
            for t in tabs
            if tab_name.strip() and _str(t.get("title")).lower() == tab_name.strip().lower()
        ),
        None,
    )
    if chosen is None and gid is not None:
        chosen = next((t for t in tabs if t.get("gid") == gid), None)
    if chosen is None:
        chosen = tabs[-1] if len(tabs) > 1 else tabs[0]
    tab = _str(chosen.get("title"), "Sheet1")
    chosen_gid = _int(chosen.get("gid"))

    rows, form_rows = await asyncio.gather(
        _fetch_values(ctx, token, sheet_id, tab, "A1:Z70", "FORMATTED_VALUE"),
        _fetch_values(ctx, token, sheet_id, tab, "A1:Z70", "FORMULA"),
    )
    monthly = [
        _str(t.get("title")) for t in tabs if _parse_month_tab(_str(t.get("title")), ctx.now().year)
    ]
    lines: list[str] = []
    num_run = 0
    for r_idx, row in enumerate(rows):
        parts = [
            f"{_idx_to_col(c)}={str(v).strip()[:24]}" for c, v in enumerate(row) if str(v).strip()
        ]
        if not parts:
            num_run = 0
            continue
        has_text = any(_parse_amount(str(v).strip()) is None for v in row if str(v).strip())
        if has_text or num_run < 2:
            lines.append(f"R{r_idx + 1}: " + " | ".join(parts))
            num_run = 0 if has_text else num_run + 1

    formula_links: list[str] = []
    for r_idx, row in enumerate(form_rows):
        for c_idx, val in enumerate(row):
            raw = str(val).strip()
            if raw.startswith("=") and not raw.upper().startswith(("=SUM(", "=SUBTOTAL(")):
                formula_links.append(f"{_idx_to_col(c_idx)}{r_idx + 1}: {raw[:40]}")
                if len(formula_links) >= 20:
                    break
        if len(formula_links) >= 20:
            break

    return {
        "spreadsheet_url": _build_sheet_url(sheet_id, chosen_gid),
        "spreadsheet_title": title,
        "tabs": [_str(t.get("title")) for t in tabs],
        "detected_monthly_tabs": monthly,
        "inspected_tab": tab,
        "grid_text": "\n".join(lines[:35]),
        "formula_links": formula_links,
    }


@agent_tool(
    name="save_sheet_map",
    label="Save Finance Sheet Map",
    description=(
        "Save the sheet blueprint and sync immediately. Each source accepts EITHER a section title "
        "label found in the sheet (resilient to row shifts) OR an A1 range (e.g. 'A1:F' for a "
        "flat ledger). Put credit-card/future spend in future_source, paid cash spend in "
        "expense_source, and any summary block in balance_source along with its exact row labels "
        "(balance_income_label, balance_investment_label, balance_free_label). Set "
        "note_column_header if a matrix has note columns, columns (role=Header pairs) if ANY "
        "section is a record table, extra_sources (comma-separated section labels) for additional "
        "important sections not covered above (e.g. shared bills or goals), highlight_style "
        "('summary_breakdown', 'progress', 'stat_grid', or 'list') and highlight_kpis "
        "(comma-separated row labels to feature as hero KPIs in Sheet Highlights), "
        "mirror_log_tab (optional flat dated ledger tab that add_entry also appends to and "
        "Transactions/Pace read from without double-counting monthly totals), and "
        "connections_note for key formula relationships."
    ),
)
async def save_sheet_map(
    ctx: ExtensionContext,
    spreadsheet_url: str,
    expense_source: str = "",
    future_source: str = "",
    income_source: str = "",
    investment_source: str = "",
    balance_source: str = "",
    balance_income_label: str = "",
    balance_investment_label: str = "",
    balance_free_label: str = "",
    note_column_header: str = "",
    columns: str = "",
    extra_sources: str = "",
    highlight_style: Literal["summary_breakdown", "progress", "stat_grid", "list"] = (
        "summary_breakdown"
    ),
    highlight_kpis: str = "",
    mirror_log_tab: str = "",
    connections_note: str = "",
    tab_mode: Literal["single", "monthly_tabs"] = "single",
    sheet_name: str = "",
    currency_symbol: str = "R$",
) -> dict[str, object]:
    token = await ctx.oauth.access_token()
    if not token:
        return {"error": "Google account is not connected for Finance Sheet yet."}
    sheet_id, gid = _parse_sheet_url(spreadsheet_url)
    if not sheet_id:
        return {"error": "Invalid Google Sheets URL."}
    if not any(
        s.strip()
        for s in (expense_source, future_source, income_source, investment_source, balance_source)
    ):
        return {"error": "Provide at least one source (label or A1 range)."}

    title, tabs = await _fetch_meta(ctx, token, sheet_id)
    chosen = next(
        (
            t
            for t in tabs
            if sheet_name.strip() and _str(t.get("title")).lower() == sheet_name.strip().lower()
        ),
        None,
    )
    if chosen is None and gid is not None:
        chosen = next((t for t in tabs if t.get("gid") == gid), None)
    if chosen is None and tabs:
        chosen = tabs[-1] if tab_mode == "monthly_tabs" else tabs[0]
    resolved_tab = _str(chosen.get("title")) if chosen else sheet_name.strip()
    resolved_gid = _int(chosen.get("gid")) if chosen else gid

    profile: dict[str, object] = {
        "spreadsheet_id": sheet_id,
        "spreadsheet_url": _build_sheet_url(sheet_id, resolved_gid),
        "spreadsheet_title": title,
        "sheet_name": resolved_tab,
        "sheet_gid": resolved_gid,
        "tab_mode": tab_mode,
        "expense_source": expense_source.strip(),
        "future_source": future_source.strip(),
        "income_source": income_source.strip(),
        "investment_source": investment_source.strip(),
        "balance_source": balance_source.strip(),
        "balance_income_label": balance_income_label.strip(),
        "balance_investment_label": balance_investment_label.strip(),
        "balance_free_label": balance_free_label.strip(),
        "note_column_header": note_column_header.strip(),
        "columns": columns.strip(),
        "extra_sources": extra_sources.strip(),
        "highlight_style": highlight_style,
        "highlight_kpis": highlight_kpis.strip(),
        "mirror_log_tab": mirror_log_tab.strip(),
        "connections_note": connections_note.strip(),
        "currency_symbol": currency_symbol.strip() or "R$",
        "header_fingerprint": "",
        "status": "ok",
        "status_message": "",
        "known_categories": [],
        "known_accounts": [],
    }
    res = await _sync_from_map(ctx, token, profile, ctx.now(), tabs_cache=tabs)
    return {
        "saved": True,
        "spreadsheet_title": title,
        "tab_mode": tab_mode,
        "synced_tabs": res.get("synced_tabs", [resolved_tab]),
        "synced_count": res["synced_count"],
        "known_categories": profile.get("known_categories", []),
        "known_accounts": profile.get("known_accounts", []),
    }


@agent_tool(
    name="add_entry",
    label="Add Finance Entry",
    description=(
        "Write an expense (cash now), future (credit card / upcoming bill), income, or investment "
        "entry into the connected Google Sheet without shifting tables or overwriting formulas."
    ),
)
async def add_entry(
    ctx: ExtensionContext,
    description: str,
    amount: float,
    tx_type: TxType = "expense",
    category: str = "",
    account: str = "",
    date: str = "",
) -> dict[str, object]:
    token = await ctx.oauth.access_token()
    if not token:
        return {"error": "Google account is not connected for Finance Sheet yet."}
    profile = await _load_profile(ctx)
    sources, _ = _profile_sources(profile) if profile else ([], "")
    if not profile or not sources:
        return {"error": "No Sheet Map saved yet. Inspect and save the sheet map first."}
    if _str(profile.get("status")) == "needs_review":
        return {"error": "Sheet structure changed. Re-map the sheet before adding new entries."}

    now = ctx.now()
    dt = _parse_date(date, now) if date.strip() else now
    sheet_id = _str(profile.get("spreadsheet_id"))
    tab = _str(profile.get("sheet_name"))
    if _str(profile.get("tab_mode")) == "monthly_tabs":
        ym_title = re.search(r"\b(20\d{2})\b", _str(profile.get("spreadsheet_title")))
        def_yr = int(ym_title.group(1)) if ym_title else now.year
        for t_name in _str_list(profile.get("synced_tabs")):
            if _parse_month_tab(t_name, def_yr) == (dt.year, dt.month):
                tab = t_name
                break

    key_map = {
        "income": "income_source",
        "future": "future_source",
        "investment": "investment_source",
        "expense": "expense_source",
    }
    raw_source = _str(profile.get(key_map[tx_type])) or _str(profile.get("expense_source"))
    if not raw_source:
        return {"error": f"No source mapped for {tx_type}."}

    all_anchors = {
        _norm(src) for _, src, _ in sources if _parse_a1_range(src) is None and _norm(src)
    }
    bal_src = _str(profile.get("balance_source"))
    if bal_src and _parse_a1_range(bal_src) is None:
        all_anchors.add(_norm(bal_src))

    grid, form_grid = await asyncio.gather(
        _fetch_values(ctx, token, sheet_id, tab, "A1:Z80", "FORMATTED_VALUE"),
        _fetch_values(ctx, token, sheet_id, tab, "A1:Z80", "FORMULA"),
    )
    resolved = _resolve_source_bounds(grid, raw_source, all_anchors)
    if resolved is None:
        return {"error": f"Could not locate '{raw_source}' on tab '{tab}'."}
    sc, ec, sr, er, section_label = resolved
    width = ec - sc + 1
    headers = [_cell(grid, sr, c) for c in range(sc, ec + 1)]
    signed_in = round(amount, 2)
    written_cell = ""
    target_row = sr + 1

    def _find_empty(col_idx: int, start_r: int, stop_r: int) -> int:
        for r in range(start_r, stop_r + 1):
            if not _cell(grid, r, col_idx) and not _cell(form_grid, r, col_idx).startswith("="):
                return r
        return -1

    if width == 2:
        start_r = sr + 1 if _parse_amount(headers[1]) is None else sr
        stop_r = max(er + 3, start_r + 10) if er > 0 else start_r + 30
        target_row = _find_empty(sc, start_r, stop_r)
        if target_row < 0:
            return {"error": f"No empty rows left in '{raw_source}'."}
        cell_rng = f"{_idx_to_col(sc)}{target_row}:{_idx_to_col(ec)}{target_row}"
        await _put_values(ctx, token, sheet_id, tab, cell_rng, [[description.strip(), signed_in]])
        written_cell = cell_rng
    else:
        col_spec = _parse_columns_spec(_str(profile.get("columns")))
        note_header_norm = _norm(_str(profile.get("note_column_header")))
        stop_scan = er if er > 0 else len(grid)
        tcols = _resolve_table_columns(headers, grid, sc, sr, stop_scan, col_spec)
        if "desc" in tcols and "amount" in tcols:
            row_vals: list[object] = ["" for _ in range(width)]
            row_vals[tcols["desc"]] = description.strip()
            has_split_sources = bool(
                _str(profile.get("income_source"))
                or _str(profile.get("future_source"))
                or _str(profile.get("balance_source"))
            )
            row_vals[tcols["amount"]] = (
                signed_in
                if (tx_type != "expense" or "type" in tcols or has_split_sources)
                else -signed_in
            )
            if "date" in tcols:
                row_vals[tcols["date"]] = dt.strftime("%d/%m/%Y")
            if "category" in tcols and category.strip():
                row_vals[tcols["category"]] = category.strip()
            if "account" in tcols and (account.strip() or section_label):
                row_vals[tcols["account"]] = account.strip() or section_label
            if "type" in tcols:
                type_val_key = {
                    "income": "income_val",
                    "expense": "expense_val",
                    "future": "future_val",
                    "investment": "investment_val",
                }[tx_type]
                row_vals[tcols["type"]] = col_spec.get(type_val_key, tx_type)
            if er > 0:
                target_row = _find_empty(sc + tcols["desc"], sr + 1, max(er + 3, sr + 15))
                if target_row < 0:
                    return {"error": f"No empty rows left in '{raw_source}'."}
                cell_rng = f"{_idx_to_col(sc)}{target_row}:{_idx_to_col(ec)}{target_row}"
                await _put_values(ctx, token, sheet_id, tab, cell_rng, [row_vals])
                written_cell = cell_rng
            else:
                q = urlencode(
                    {"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"}
                )
                full = f"{_quote_tab(tab)}!{_idx_to_col(sc)}{sr}:{_idx_to_col(ec)}"
                url = (
                    f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}"
                    f"/values/{quote(full, safe='')}:append?{q}"
                )
                resp = await ctx.http.post(
                    url,
                    headers={"Authorization": f"Bearer {token}"},
                    json_body={"values": [row_vals]},
                )
                if resp.status_code not in (200, 201):
                    raise RuntimeError(format_http_error("Google Sheets append failed", resp))
                target_row = len(grid) + 1
                written_cell = f"{_idx_to_col(sc)}{target_row}:{_idx_to_col(ec)}{target_row}"
        else:
            cat_norm = _norm(category)
            amt_col = -1
            desc_col: int | None = None
            for i, h in enumerate(headers):
                if cat_norm and _norm(h) and (cat_norm in _norm(h) or _norm(h) in cat_norm):
                    amt_col = sc + i
                    if i + 1 < len(headers) and _is_note_column(
                        grid, headers, i + 1, sc, sr, stop_scan, note_header_norm
                    ):
                        desc_col = sc + i + 1
                    break
            if amt_col < 0:
                valid_headers = ", ".join(h for h in headers if h)
                return {
                    "error": (
                        f"Category '{category}' did not match any column in '{raw_source}' "
                        f"(headers: {valid_headers}). Do not retry with column headers as "
                        f"categories; if '{raw_source}' is a record table, re-save the sheet "
                        "map with `columns` set for its headers."
                    )
                }
            stop_r = max(er + 3, sr + 25) if er > 0 else sr + 35
            target_row = _find_empty(amt_col, sr + 1, stop_r)
            if target_row < 0:
                return {"error": f"No empty rows left for '{category}' in '{raw_source}'."}
            await _put_values(
                ctx, token, sheet_id, tab, f"{_idx_to_col(amt_col)}{target_row}", [[signed_in]]
            )
            written_cell = f"{_idx_to_col(amt_col)}{target_row}"
            if desc_col is not None and description.strip():
                await _put_values(
                    ctx,
                    token,
                    sheet_id,
                    tab,
                    f"{_idx_to_col(desc_col)}{target_row}",
                    [[description.strip()]],
                )
                written_cell += f",{_idx_to_col(desc_col)}{target_row}"

    await ctx.records.upsert(
        _make_tx(
            ext_id=f"tx:{tab}:add:{written_cell}",
            tab=tab,
            row_num=target_row,
            occurred_at=dt,
            desc=description.strip() or category.strip(),
            category=category.strip() or "Uncategorized",
            account=account.strip() or section_label,
            status="",
            amount=signed_in,
            tx_type=tx_type,
        )
    )
    await ctx.events.emit(
        "transaction_added",
        {
            "description": description.strip() or category.strip(),
            "category": category.strip() or "Uncategorized",
            "amount": signed_in,
            "tx_type": tx_type,
            "account": account.strip() or section_label,
            "tab": tab,
            "occurred_at": dt.isoformat(),
        },
    )

    mirror_cell = ""
    mirror_tab = _str(profile.get("mirror_log_tab"))
    if mirror_tab and mirror_tab.lower() != tab.lower():
        m_grid = await _fetch_values(ctx, token, sheet_id, mirror_tab, "A1:Z20", "FORMATTED_VALUE")
        m_headers = [str(v).strip() for v in m_grid[0]] if m_grid else []
        if m_headers:
            m_col_spec = _parse_columns_spec(_str(profile.get("columns")))
            m_cols = _resolve_table_columns(m_headers, m_grid, 0, 1, len(m_grid), m_col_spec)
            if "desc" in m_cols and "amount" in m_cols:
                m_row: list[object] = ["" for _ in range(len(m_headers))]
                m_row[m_cols["desc"]] = description.strip() or category.strip()
                m_row[m_cols["amount"]] = signed_in
                if "date" in m_cols:
                    m_row[m_cols["date"]] = dt.strftime("%d/%m/%Y")
                if "category" in m_cols and category.strip():
                    m_row[m_cols["category"]] = category.strip()
                if "account" in m_cols and (account.strip() or section_label):
                    m_row[m_cols["account"]] = account.strip() or section_label
                if "type" in m_cols:
                    type_val_key = {
                        "income": "income_val",
                        "expense": "expense_val",
                        "future": "future_val",
                        "investment": "investment_val",
                    }[tx_type]
                    m_row[m_cols["type"]] = m_col_spec.get(
                        type_val_key, account.strip() or section_label or tx_type
                    )
                mirror_cell = await _append_values(
                    ctx,
                    token,
                    sheet_id,
                    mirror_tab,
                    f"A1:{_idx_to_col(len(m_headers) - 1)}",
                    [m_row],
                )
                await ctx.records.upsert(
                    _make_tx(
                        ext_id=f"tx:{mirror_tab}:log:{mirror_cell}",
                        tab=mirror_tab,
                        row_num=len(m_grid) + 1,
                        occurred_at=dt,
                        desc=description.strip() or category.strip(),
                        category=category.strip() or "Uncategorized",
                        account=account.strip() or section_label,
                        status="",
                        amount=signed_in,
                        tx_type=tx_type,
                    ).model_copy(update={"record_type": LOG_RECORD_TYPE})
                )

    sym = _currency(ctx, profile)
    result: dict[str, object] = {
        "saved": True,
        "sheet_name": tab,
        "cell": written_cell,
        "amount": _fmt_money(signed_in if tx_type == "income" else -signed_in, sym),
        "tx_type": tx_type,
    }
    if mirror_cell:
        result["mirror_log_tab"] = mirror_tab
        result["mirror_log_cell"] = mirror_cell
    return result
