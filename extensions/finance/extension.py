import asyncio
import hashlib
import re
import unicodedata
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import quote, urlencode

from ai_companion.domain.sdk import (
    BreakdownItem,
    BreakdownWidget,
    ChartSeries,
    ChartWidget,
    ExtensionContext,
    ExtensionRecord,
    ListItem,
    ListWidget,
    RecordInput,
    Tone,
    WorldStateSlice,
    agent_tool,
    format_http_error,
    summarize,
    sync,
    widget,
)

SHEETS_API_BASE = "https://sheets.googleapis.com/v4/spreadsheets"
PROFILE_RECORD_TYPE = "sheet_profile"
PROFILE_EXTERNAL_ID = "profile:active"
TX_RECORD_TYPE = "transaction"
BAL_RECORD_TYPE = "balance_snapshot"
CUSTOM_RECORD_TYPE = "custom_section"

TxType = Literal["expense", "future", "income", "investment"]

MONTH_MAP: dict[str, int] = {
    "janeiro": 1,
    "jan": 1,
    "january": 1,
    "fevereiro": 2,
    "fev": 2,
    "feb": 2,
    "february": 2,
    "marco": 3,
    "mar": 3,
    "march": 3,
    "abril": 4,
    "abr": 4,
    "apr": 4,
    "april": 4,
    "maio": 5,
    "mai": 5,
    "may": 5,
    "junho": 6,
    "jun": 6,
    "june": 6,
    "julho": 7,
    "jul": 7,
    "july": 7,
    "agosto": 8,
    "ago": 8,
    "aug": 8,
    "august": 8,
    "setembro": 9,
    "set": 9,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "outubro": 10,
    "out": 10,
    "oct": 10,
    "october": 10,
    "novembro": 11,
    "nov": 11,
    "november": 11,
    "dezembro": 12,
    "dez": 12,
    "dec": 12,
    "december": 12,
}
BREAKDOWN_TONES: tuple[Tone, ...] = ("primary", "warm", "lavender", "positive")


def _norm(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _str(value: object, default: str = "") -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return default


def _int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return default
    return default


def _float(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        parsed = _parse_amount(value)
        return parsed if parsed is not None else default
    return default


def _str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(x).strip() for x in value if str(x).strip()]


def _parse_sheet_url(raw: str) -> tuple[str, int | None]:
    text = raw.strip()
    if not text:
        return "", None
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", text)
    sheet_id = m.group(1) if m else text.split("?")[0].split("#")[0].strip("/")
    g = re.search(r"(?:[?#&]|^)gid=(\d+)", text)
    return sheet_id, int(g.group(1)) if g else None


def _build_sheet_url(sheet_id: str, gid: int | None = None) -> str:
    if not sheet_id:
        return ""
    base = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
    return f"{base}#gid={gid}" if gid is not None else base


def _col_to_idx(letter: str) -> int:
    cleaned = re.sub(r"[^A-Za-z]", "", letter).upper()
    if not cleaned:
        return -1
    total = 0
    for ch in cleaned:
        total = total * 26 + (ord(ch) - ord("A") + 1)
    return total - 1


def _idx_to_col(idx: int) -> str:
    if idx < 0:
        return "A"
    chars: list[str] = []
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        chars.append(chr(ord("A") + rem))
    return "".join(reversed(chars))


def _parse_a1_range(raw: str) -> tuple[int, int, int, int] | None:
    cleaned = raw.strip().split("!")[-1].replace("$", "")
    m = re.fullmatch(r"([A-Za-z]+)(\d+):([A-Za-z]+)(\d*)", cleaned)
    if not m:
        return None
    sc, sr, ec, er = m.groups()
    s_idx, e_idx = _col_to_idx(sc), _col_to_idx(ec)
    if s_idx > e_idx:
        s_idx, e_idx = e_idx, s_idx
    return s_idx, e_idx, max(1, int(sr)), int(er) if er else 0


def _parse_amount(raw: object) -> float | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip()
    if not text:
        return None
    neg = (text.startswith("(") and text.endswith(")")) or ("-" in text)
    cleaned = re.sub(r"[^0-9.,]", "", text)
    if not cleaned:
        return None
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        cleaned = (
            "".join(parts[:-1]) + "." + parts[-1] if len(parts[-1]) in (1, 2) else "".join(parts)
        )
    try:
        val = float(cleaned)
    except ValueError:
        return None
    return -abs(val) if neg else val


def _parse_date(raw: object, fallback: datetime) -> datetime:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and 20000 < float(raw) < 80000:
        return datetime(1899, 12, 30, tzinfo=UTC) + timedelta(days=int(raw))
    text = str(raw).strip()
    if not text:
        return fallback
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return fallback


def _parse_month_tab(name: str, default_year: int) -> tuple[int, int] | None:
    norm = _norm(name)
    if not norm:
        return None
    ym = re.search(r"\b(20\d{2})\b", norm)
    year = int(ym.group(1)) if ym else default_year
    iso = re.search(r"\b(20\d{2})[-/_](\d{1,2})\b", norm)
    if iso and 1 <= int(iso.group(2)) <= 12:
        return int(iso.group(1)), int(iso.group(2))
    for tok in re.findall(r"[a-z]+", norm):
        if tok in MONTH_MAP:
            return year, MONTH_MAP[tok]
    return None


def _fmt_money(amount: float, symbol: str) -> str:
    prefix = symbol.strip() or "R$"
    return f"{'-' if amount < 0 else ''}{prefix} {abs(amount):,.2f}"


def _currency(ctx: ExtensionContext, profile: dict[str, object] | None) -> str:
    if profile and _str(profile.get("currency_symbol")):
        return _str(profile.get("currency_symbol"))
    return _str(ctx.config.get("currency_symbol"), "R$")


def _fingerprint(rows: list[list[object]]) -> str:
    raw = "|".join(_norm(str(c)) for row in rows for c in row if str(c).strip())
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _quote_tab(name: str) -> str:
    return f"'{name.replace(chr(39), chr(39) * 2)}'"


async def _fetch_meta(
    ctx: ExtensionContext, token: str, sheet_id: str
) -> tuple[str, list[dict[str, object]]]:
    url = f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}"
    resp = await ctx.http.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        params={"fields": "properties.title,sheets.properties(sheetId,title,index)"},
    )
    if resp.status_code != 200:
        raise RuntimeError(format_http_error("Google Sheets metadata request failed", resp))
    body = resp.json()
    if not isinstance(body, dict):
        raise RuntimeError("Unexpected response from Google Sheets.")
    props = body.get("properties")
    title = _str(props.get("title") if isinstance(props, dict) else "", "Finance Sheet")
    tabs: list[dict[str, object]] = []
    sheets = body.get("sheets")
    if isinstance(sheets, list):
        for item in sheets:
            sp = item.get("properties") if isinstance(item, dict) else None
            if isinstance(sp, dict):
                tabs.append({"title": _str(sp.get("title")), "gid": _int(sp.get("sheetId"))})
    return title, tabs


async def _fetch_values(
    ctx: ExtensionContext,
    token: str,
    sheet_id: str,
    tab: str,
    a1: str,
    render: Literal["FORMATTED_VALUE", "FORMULA"] = "FORMATTED_VALUE",
) -> list[list[object]]:
    full = f"{_quote_tab(tab)}!{a1}"
    url = f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}/values/{quote(full, safe='')}"
    resp = await ctx.http.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        params={"valueRenderOption": render},
    )
    if resp.status_code != 200:
        raise RuntimeError(format_http_error("Google Sheets read failed", resp))
    body = resp.json()
    vals = body.get("values") if isinstance(body, dict) else None
    return [r for r in vals if isinstance(r, list)] if isinstance(vals, list) else []


async def _put_values(
    ctx: ExtensionContext,
    token: str,
    sheet_id: str,
    tab: str,
    a1: str,
    values: list[list[object]],
) -> None:
    full = f"{_quote_tab(tab)}!{a1}"
    query = urlencode({"valueInputOption": "USER_ENTERED"})
    url = f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}/values/{quote(full, safe='')}?{query}"
    resp = await ctx.http.put(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json_body={"values": values},
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(format_http_error("Google Sheets update failed", resp))


async def _load_profile(ctx: ExtensionContext) -> dict[str, object] | None:
    for rec in await ctx.records.query(record_type=PROFILE_RECORD_TYPE, limit=5):
        if rec.external_id == PROFILE_EXTERNAL_ID:
            return dict(rec.payload)
    return None


async def _save_profile(ctx: ExtensionContext, profile: dict[str, object], now: datetime) -> None:
    await ctx.records.upsert(
        RecordInput(
            record_type=PROFILE_RECORD_TYPE,
            external_id=PROFILE_EXTERNAL_ID,
            occurred_at=now,
            payload=profile,
        )
    )


def _cell(grid: list[list[object]], r_1based: int, c_idx: int) -> str:
    r = r_1based - 1
    if r < 0 or r >= len(grid) or c_idx < 0 or c_idx >= len(grid[r]):
        return ""
    return str(grid[r][c_idx]).strip()


def _is_sum_formula(formula_grid: list[list[object]], r_1based: int, c_idx: int) -> bool:
    raw = _cell(formula_grid, r_1based, c_idx).upper()
    return raw.startswith(("=SUM(", "=SUBTOTAL(", "=SUMIF("))


def _parse_columns_spec(raw: str) -> dict[str, str]:
    spec: dict[str, str] = {}
    for part in raw.split(","):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        kn, vn = k.strip().lower(), v.strip()
        if kn and vn:
            spec[kn] = vn
    return spec


def _is_date_text(raw: str) -> bool:
    text = raw.strip()
    if len(text) < 8:
        return False
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            datetime.strptime(text[:10], fmt)
            return True
        except ValueError:
            continue
    return False


def _resolve_source_bounds(
    grid: list[list[object]],
    source: str,
    all_anchor_norms: set[str],
) -> tuple[int, int, int, int, str] | None:
    """Resolve an A1 range or label into (start_col, end_col, header_row, end_row, label)."""
    a1 = _parse_a1_range(source)
    if a1 is not None:
        sc, ec, sr, er = a1
        return sc, ec, sr, er, _cell(grid, sr - 1, sc)

    needle = _norm(source)
    if not needle:
        return None

    anchor_pos: tuple[int, int] | None = None
    for r_idx, row in enumerate(grid):
        for c_idx, val in enumerate(row):
            if _norm(str(val)) == needle:
                anchor_pos = (r_idx + 1, c_idx)
                break
        if anchor_pos is not None:
            break
    if anchor_pos is None:
        return None

    anchor_row, sc = anchor_pos
    hdr_row = anchor_row + 1
    if hdr_row > len(grid):
        return None

    # Detect contiguous width of the section on hdr_row
    ec = sc
    while ec + 1 < len(grid[hdr_row - 1]) and _cell(grid, hdr_row, ec + 1):
        ec += 1
    if ec == sc and hdr_row + 1 <= len(grid) and _cell(grid, hdr_row + 1, sc + 1):
        ec = sc + 1

    # Scan down until 2 consecutive empty rows or another known section anchor
    end_row = hdr_row
    empty_streak = 0
    for r in range(hdr_row + 1, len(grid) + 1):
        row_vals = [_cell(grid, r, c) for c in range(sc, ec + 1)]
        if not any(row_vals):
            empty_streak += 1
            if empty_streak >= 2:
                break
            continue
        first_norm = _norm(row_vals[0])
        has_adjacent_value = any(row_vals[1:])
        if (
            first_norm
            and not has_adjacent_value
            and first_norm in all_anchor_norms
            and first_norm != needle
        ):
            break
        empty_streak = 0
        end_row = r

    return sc, ec, hdr_row, end_row, _cell(grid, anchor_row, sc)


def _make_tx(
    *,
    ext_id: str,
    tab: str,
    row_num: int,
    occurred_at: datetime,
    desc: str,
    category: str,
    account: str,
    status: str,
    amount: float,
    tx_type: TxType,
) -> RecordInput:
    signed = amount if tx_type == "income" else -amount
    return RecordInput(
        record_type=TX_RECORD_TYPE,
        external_id=ext_id,
        occurred_at=occurred_at,
        payload={
            "row_number": row_num,
            "sheet_name": tab,
            "date": occurred_at.date().isoformat(),
            "description": desc or category,
            "category": category or ("Investments" if tx_type == "investment" else "Uncategorized"),
            "account": account,
            "status": status,
            "amount": round(abs(signed), 2),
            "signed_amount": round(signed, 2),
            "tx_type": tx_type,
        },
    )


def _resolve_table_columns(
    headers: list[str],
    grid: list[list[object]],
    sc: int,
    sr: int,
    stop_row: int,
    col_spec: dict[str, str],
) -> dict[str, int]:
    cols: dict[str, int] = {}
    role_keys = (
        "date",
        "desc",
        "amount",
        "category",
        "type",
        "account",
        "status",
        "income",
        "expense",
        "note",
    )
    for role in role_keys:
        targets = [_norm(t) for t in col_spec.get(role, "").split("|") if _norm(t)]
        if not targets:
            continue
        for idx, raw in enumerate(headers):
            if _norm(raw) in targets:
                cols[role] = idx
                break
    if "desc" in cols and ("amount" in cols or ("income" in cols and "expense" in cols)):
        return cols

    # Pure structural inference when no explicit column spec was given:
    # A record table has exactly one numeric column and at least one text column.
    num_cols: list[int] = []
    date_cols: list[int] = []
    text_cols: list[int] = []
    sample_end = min(stop_row, sr + 25)
    for idx in range(len(headers)):
        n_num = n_date = n_text = 0
        for r in range(sr + 1, sample_end + 1):
            val = _cell(grid, r, sc + idx)
            if not val:
                continue
            if _is_date_text(val):
                n_date += 1
            elif _parse_amount(val) is not None:
                n_num += 1
            else:
                n_text += 1
        total = n_num + n_date + n_text
        if total == 0:
            continue
        if n_date >= n_num and n_date >= n_text:
            date_cols.append(idx)
        elif n_num >= n_text:
            num_cols.append(idx)
        else:
            text_cols.append(idx)

    if len(num_cols) == 1 and text_cols:
        inferred: dict[str, int] = {"amount": num_cols[0], "desc": text_cols[0]}
        if date_cols:
            inferred["date"] = date_cols[0]
        if len(text_cols) >= 2:
            inferred["category"] = text_cols[1]
        return inferred
    return {}


def _is_note_column(
    grid: list[list[object]],
    headers: list[str],
    idx: int,
    sc: int,
    sr: int,
    stop_row: int,
    note_header_norm: str,
) -> bool:
    if idx <= 0 or idx >= len(headers):
        return False
    if note_header_norm and _norm(headers[idx]) == note_header_norm:
        return True
    # Pure structural fallback: adjacent column with non-numeric text values and 0 numbers
    n_num = n_text = 0
    for r in range(sr + 1, min(stop_row, sr + 25) + 1):
        val = _cell(grid, r, sc + idx)
        if not val:
            continue
        if _parse_amount(val) is not None:
            n_num += 1
        else:
            n_text += 1
    return n_text > 0 and n_num == 0


def _parse_balance_source(
    *,
    grid: list[list[object]],
    source: str,
    all_anchors: set[str],
    income_label: str,
    investment_label: str,
    free_label: str,
    tab: str,
    fallback_dt: datetime,
) -> tuple[RecordInput | None, list[object]]:
    resolved = _resolve_source_bounds(grid, source, all_anchors)
    if resolved is None:
        return None, []
    sc, ec, sr, er, label = resolved
    stop_row = er if er > 0 else len(grid)
    hdr_snap: list[object] = [label or _cell(grid, sr, sc)]
    val_col = sc + 1 if ec >= sc + 1 else sc

    inc_n = _norm(income_label)
    inv_n = _norm(investment_label)
    free_n = _norm(free_label)

    income = 0.0
    expense = 0.0
    invested = 0.0
    free_bal: float | None = None
    found_any = False

    for r in range(sr, stop_row + 1):
        row_label = _cell(grid, r, sc)
        if not row_label:
            continue
        amt = _parse_amount(_cell(grid, r, val_col))
        if amt is None:
            continue
        found_any = True
        ln = _norm(row_label)
        if free_n and (ln == free_n or free_n in ln):
            free_bal = round(amt, 2)
        elif inc_n and (ln == inc_n or inc_n in ln):
            income += abs(amt)
        elif inv_n and (ln == inv_n or inv_n in ln):
            invested += abs(amt)
        else:
            expense += abs(amt)

    if not found_any:
        return None, hdr_snap

    resolved_free = round(free_bal if free_bal is not None else (income - expense - invested), 2)
    return (
        RecordInput(
            record_type=BAL_RECORD_TYPE,
            external_id=f"bal:{tab}",
            occurred_at=fallback_dt,
            payload={
                "sheet_name": tab,
                "income": round(income, 2),
                "expense": round(expense, 2),
                "invested": round(invested, 2),
                "free_balance": resolved_free,
            },
        ),
        hdr_snap,
    )


def _parse_custom_source(
    *,
    grid: list[list[object]],
    formula_grid: list[list[object]],
    source: str,
    all_anchors: set[str],
    tab: str,
    fallback_dt: datetime,
) -> tuple[RecordInput | None, list[object]]:
    resolved = _resolve_source_bounds(grid, source, all_anchors)
    if resolved is None:
        return None, []
    sc, ec, sr, er, label = resolved
    stop_row = er if er > 0 else len(grid)
    section_name = label or source.strip()
    hdr_vals = [_cell(grid, sr, c) for c in range(sc, ec + 1)]
    first_is_hdr = ec >= sc + 1 and _parse_amount(hdr_vals[1]) is None
    data_start = sr + 1 if first_is_hdr else sr
    items: list[dict[str, object]] = []
    for r in range(data_start, stop_row + 1):
        row_cells = [_cell(grid, r, c) for c in range(sc, ec + 1)]
        if not any(row_cells):
            continue
        title = row_cells[0]
        if not title:
            continue
        val = ""
        num_val: float | None = None
        is_formula = False
        detail_parts: list[str] = []
        for offset, cell_val in enumerate(row_cells[1:], start=1):
            if not cell_val:
                continue
            parsed = _parse_amount(cell_val)
            if not val and parsed is not None:
                val = cell_val
                num_val = round(parsed, 2)
                is_formula = _cell(formula_grid, r, sc + offset).startswith("=")
            else:
                detail_parts.append(cell_val)
        if not val and detail_parts:
            val = detail_parts.pop(0)
        items.append(
            {
                "label": title,
                "value": val,
                "numeric": num_val,
                "is_formula": is_formula,
                "detail": " · ".join(detail_parts),
            }
        )
        if len(items) >= 25:
            break
    if not items:
        return None, [section_name]
    return (
        RecordInput(
            record_type=CUSTOM_RECORD_TYPE,
            external_id=f"custom:{tab}:{_norm(section_name)}",
            occurred_at=fallback_dt,
            payload={"section": section_name, "sheet_name": tab, "items": items},
        ),
        [section_name],
    )


def _parse_source_from_grid(
    *,
    grid: list[list[object]],
    formula_grid: list[list[object]],
    source: str,
    all_anchors: set[str],
    default_type: Literal["expense", "future", "income", "investment", "auto"],
    col_spec: dict[str, str],
    note_header_norm: str,
    tab: str,
    fallback_dt: datetime,
    tag: str,
) -> tuple[list[RecordInput], list[object]]:
    resolved = _resolve_source_bounds(grid, source, all_anchors)
    if resolved is None:
        return [], []
    sc, ec, sr, er, section_label = resolved
    stop_row = er if er > 0 else len(grid)
    width = ec - sc + 1
    header_vals = [_cell(grid, sr, c) for c in range(sc, ec + 1)]
    header_snap: list[object] = list(header_vals)

    # 1. Two-column Label | Amount block
    if width == 2:
        records: list[RecordInput] = []
        tx_t: TxType = default_type if default_type != "auto" else "expense"
        first_is_hdr = _parse_amount(header_vals[1]) is None
        data_start = sr + 1 if first_is_hdr else sr
        for r in range(data_start, stop_row + 1):
            label = _cell(grid, r, sc)
            if not label or _is_sum_formula(formula_grid, r, sc + 1):
                continue
            amt = _parse_amount(_cell(grid, r, sc + 1))
            if amt is None or abs(amt) <= 0:
                continue
            records.append(
                _make_tx(
                    ext_id=f"tx:{tab}:{tag}:{r}",
                    tab=tab,
                    row_num=r,
                    occurred_at=fallback_dt,
                    desc=label,
                    category=section_label or label,
                    account="",
                    status="",
                    amount=amt,
                    tx_type=tx_t,
                )
            )
        return records, header_snap

    # 2. Standard or bounded Table
    tcols = _resolve_table_columns(header_vals, grid, sc, sr, stop_row, col_spec)
    if "desc" in tcols and ("amount" in tcols or ("income" in tcols and "expense" in tcols)):
        inc_val = _norm(col_spec.get("income_val", ""))
        exp_val = _norm(col_spec.get("expense_val", ""))
        fut_val = _norm(col_spec.get("future_val", ""))
        inv_val = _norm(col_spec.get("investment_val", ""))
        records = []
        for r in range(sr + 1, stop_row + 1):
            desc = _cell(grid, r, sc + tcols["desc"])
            if not desc:
                continue
            cat = _cell(grid, r, sc + tcols["category"]) if "category" in tcols else ""
            acct = _cell(grid, r, sc + tcols["account"]) if "account" in tcols else section_label
            st = _cell(grid, r, sc + tcols["status"]) if "status" in tcols else ""
            dt = (
                _parse_date(_cell(grid, r, sc + tcols["date"]), fallback_dt)
                if "date" in tcols
                else fallback_dt
            )
            tx_t = "expense"
            row_amt: float | None = None
            if default_type != "auto":
                tx_t = default_type
                if not _is_sum_formula(formula_grid, r, sc + tcols["amount"]):
                    row_amt = _parse_amount(_cell(grid, r, sc + tcols["amount"]))
            elif "income" in tcols and "expense" in tcols and "amount" not in tcols:
                inc = _parse_amount(_cell(grid, r, sc + tcols["income"]))
                exp = _parse_amount(_cell(grid, r, sc + tcols["expense"]))
                if inc is not None and abs(inc) > 0:
                    tx_t, row_amt = "income", abs(inc)
                elif exp is not None and abs(exp) > 0:
                    tx_t, row_amt = "expense", abs(exp)
            else:
                if not _is_sum_formula(formula_grid, r, sc + tcols["amount"]):
                    parsed = _parse_amount(_cell(grid, r, sc + tcols["amount"]))
                    if parsed is not None and abs(parsed) > 0:
                        if "type" in tcols:
                            tn = _norm(_cell(grid, r, sc + tcols["type"]))
                            if inv_val and tn == inv_val:
                                tx_t, row_amt = "investment", parsed
                            elif fut_val and tn == fut_val:
                                tx_t, row_amt = "future", parsed
                            elif inc_val and tn == inc_val:
                                tx_t, row_amt = "income", parsed
                            elif exp_val and tn == exp_val:
                                tx_t, row_amt = "expense", parsed
                            else:
                                tx_t = "income" if parsed >= 0 else "expense"
                                row_amt = abs(parsed)
                        else:
                            tx_t = "income" if parsed >= 0 else "expense"
                            row_amt = abs(parsed)
            if row_amt is None or abs(row_amt) <= 0:
                continue
            records.append(
                _make_tx(
                    ext_id=f"tx:{tab}:{tag}:{r}",
                    tab=tab,
                    row_num=r,
                    occurred_at=dt,
                    desc=desc,
                    category=cat,
                    account=acct,
                    status=st,
                    amount=row_amt,
                    tx_type=tx_t,
                )
            )
        return records, header_snap

    # 3. Category-as-columns grid
    cat_specs: list[tuple[str, int, int | None]] = []
    i = 0
    while i < len(header_vals):
        name = header_vals[i].strip()
        if (
            not name
            or _parse_amount(name) is not None
            or _is_note_column(grid, header_vals, i, sc, sr, stop_row, note_header_norm)
        ):
            i += 1
            continue
        desc_c = (
            sc + i + 1
            if i + 1 < len(header_vals)
            and _is_note_column(grid, header_vals, i + 1, sc, sr, stop_row, note_header_norm)
            else None
        )
        cat_specs.append((name, sc + i, desc_c))
        i += 2 if desc_c is not None else 1
    if not cat_specs:
        return [], header_snap

    tx_t = default_type if default_type != "auto" else "expense"
    records = []
    for r in range(sr + 1, stop_row + 1):
        for cat_name, amt_c, desc_c in cat_specs:
            if _is_sum_formula(formula_grid, r, amt_c):
                continue
            amt = _parse_amount(_cell(grid, r, amt_c))
            if amt is None or abs(amt) <= 0:
                continue
            desc = _cell(grid, r, desc_c) if desc_c is not None else ""
            records.append(
                _make_tx(
                    ext_id=f"tx:{tab}:{tag}:{_idx_to_col(amt_c)}{r}",
                    tab=tab,
                    row_num=r,
                    occurred_at=fallback_dt,
                    desc=desc or cat_name,
                    category=cat_name,
                    account=section_label,
                    status="",
                    amount=amt,
                    tx_type=tx_t,
                )
            )
    return records, header_snap


def _resolve_tabs(
    profile: dict[str, object],
    all_tabs: list[dict[str, object]],
    now: datetime,
) -> list[tuple[str, datetime]]:
    tab_mode = _str(profile.get("tab_mode"), "single")
    title = _str(profile.get("spreadsheet_title"))
    ym_title = re.search(r"\b(20\d{2})\b", title)
    default_year = int(ym_title.group(1)) if ym_title else now.year

    if tab_mode == "monthly_tabs" and all_tabs:
        matched: list[tuple[tuple[int, int], str]] = []
        for tab in all_tabs:
            t_name = _str(tab.get("title"))
            ym = _parse_month_tab(t_name, default_year)
            if ym is not None:
                matched.append((ym, t_name))
        matched.sort(key=lambda pair: pair[0])
        out: list[tuple[str, datetime]] = []
        for (yr, mo), t_name in matched[-12:]:
            dt = (
                now
                if (yr == now.year and mo == now.month)
                else datetime(yr, mo, 15, 12, 0, tzinfo=UTC)
            )
            out.append((t_name, dt))
        if out:
            return out

    sheet_name = _str(profile.get("sheet_name"))
    if sheet_name:
        ym = _parse_month_tab(sheet_name, default_year)
        if ym and (ym[0] != now.year or ym[1] != now.month):
            return [(sheet_name, datetime(ym[0], ym[1], 15, 12, 0, tzinfo=UTC))]
        return [(sheet_name, now)]
    return []


def _profile_sources(
    profile: dict[str, object],
) -> tuple[
    list[tuple[str, str, Literal["expense", "future", "income", "investment", "auto"]]], str
]:
    items: list[tuple[str, str, Literal["expense", "future", "income", "investment", "auto"]]] = []
    inc = _str(profile.get("income_source"))
    exp = _str(profile.get("expense_source"))
    fut = _str(profile.get("future_source"))
    inv = _str(profile.get("investment_source"))
    bal = _str(profile.get("balance_source"))
    if inc:
        items.append(("inc", inc, "income"))
    if exp:
        items.append(("exp", exp, "expense" if (inc or bal or fut) else "auto"))
    if fut:
        items.append(("fut", fut, "future"))
    if inv:
        items.append(("inv", inv, "investment"))
    return items, bal


async def _sync_from_map(
    ctx: ExtensionContext,
    token: str,
    profile: dict[str, object],
    now: datetime,
    *,
    tabs_cache: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    sheet_id = _str(profile.get("spreadsheet_id"))
    sources, balance_source = _profile_sources(profile)
    if not sheet_id or (not sources and not balance_source):
        return {"status": "unmapped", "synced_count": 0}

    all_tabs = tabs_cache or []
    if _str(profile.get("tab_mode")) == "monthly_tabs" and not all_tabs:
        _, all_tabs = await _fetch_meta(ctx, token, sheet_id)
    tabs_to_sync = _resolve_tabs(profile, all_tabs, now)
    if not tabs_to_sync:
        return {"status": "unmapped", "synced_count": 0}

    all_anchors = {
        _norm(src) for _, src, _ in sources if _parse_a1_range(src) is None and _norm(src)
    }
    if balance_source and _parse_a1_range(balance_source) is None:
        all_anchors.add(_norm(balance_source))
    extra_sources = [s.strip() for s in _str(profile.get("extra_sources")).split(",") if s.strip()]
    for ex in extra_sources:
        if _parse_a1_range(ex) is None and _norm(ex):
            all_anchors.add(_norm(ex))

    async def _fetch_tab_pair(t_name: str) -> tuple[list[list[object]], list[list[object]]]:
        val_grid, form_grid = await asyncio.gather(
            _fetch_values(ctx, token, sheet_id, t_name, "A1:Z80", "FORMATTED_VALUE"),
            _fetch_values(ctx, token, sheet_id, t_name, "A1:Z80", "FORMULA"),
        )
        return val_grid, form_grid

    tab_pairs = await asyncio.gather(*[_fetch_tab_pair(t_name) for t_name, _ in tabs_to_sync])

    saved_fp = _str(profile.get("header_fingerprint"))
    parsed_records: list[RecordInput] = []
    balance_records: list[RecordInput] = []
    custom_records: list[RecordInput] = []
    categories: set[str] = set()
    accounts: set[str] = set()
    synced_tabs: list[str] = []

    col_spec = _parse_columns_spec(_str(profile.get("columns")))
    note_header_norm = _norm(_str(profile.get("note_column_header")))
    bal_inc_lbl = _str(profile.get("balance_income_label"))
    bal_inv_lbl = _str(profile.get("balance_investment_label"))
    bal_free_lbl = _str(profile.get("balance_free_label"))

    for idx, ((t_name, fallback_dt), (grid, form_grid)) in enumerate(
        zip(tabs_to_sync, tab_pairs, strict=True)
    ):
        synced_tabs.append(t_name)
        hdr_rows: list[list[object]] = []
        for tag, src, r_type in sources:
            recs, hdr = _parse_source_from_grid(
                grid=grid,
                formula_grid=form_grid,
                source=src,
                all_anchors=all_anchors,
                default_type=r_type,
                col_spec=col_spec,
                note_header_norm=note_header_norm,
                tab=t_name,
                fallback_dt=fallback_dt,
                tag=tag,
            )
            parsed_records.extend(recs)
            if hdr:
                hdr_rows.append(hdr)
        if balance_source:
            bal_rec, bal_hdr = _parse_balance_source(
                grid=grid,
                source=balance_source,
                all_anchors=all_anchors,
                income_label=bal_inc_lbl,
                investment_label=bal_inv_lbl,
                free_label=bal_free_lbl,
                tab=t_name,
                fallback_dt=fallback_dt,
            )
            if bal_rec is not None:
                balance_records.append(bal_rec)
            if bal_hdr:
                hdr_rows.append(bal_hdr)

        if idx == len(tabs_to_sync) - 1:
            for ex in extra_sources:
                ex_rec, _ = _parse_custom_source(
                    grid=grid,
                    formula_grid=form_grid,
                    source=ex,
                    all_anchors=all_anchors,
                    tab=t_name,
                    fallback_dt=fallback_dt,
                )
                if ex_rec is not None:
                    custom_records.append(ex_rec)
            live_fp = _fingerprint(hdr_rows)
            if saved_fp and live_fp != saved_fp:
                profile["status"] = "needs_review"
                profile["status_message"] = "Sheet structure changed. Ask Nebi to re-map."
                await _save_profile(ctx, profile, now)
                return {"status": "needs_review", "synced_count": 0}
            if not saved_fp:
                profile["header_fingerprint"] = live_fp

    for rec in parsed_records:
        cat = _str(rec.payload.get("category"))
        if cat and cat != "Uncategorized":
            categories.add(cat)
        acct = _str(rec.payload.get("account"))
        if acct:
            accounts.add(acct)

    existing_tx = await ctx.records.query(record_type=TX_RECORD_TYPE, limit=1500)
    new_tx_ids = {r.external_id for r in parsed_records}
    for old in existing_tx:
        if old.external_id not in new_tx_ids:
            await ctx.records.delete(old.external_id)

    existing_bal = await ctx.records.query(record_type=BAL_RECORD_TYPE, limit=50)
    new_bal_ids = {r.external_id for r in balance_records}
    for old in existing_bal:
        if old.external_id not in new_bal_ids:
            await ctx.records.delete(old.external_id)

    existing_custom = await ctx.records.query(record_type=CUSTOM_RECORD_TYPE, limit=50)
    new_custom_ids = {r.external_id for r in custom_records}
    for old in existing_custom:
        if old.external_id not in new_custom_ids:
            await ctx.records.delete(old.external_id)

    if parsed_records:
        await ctx.records.upsert_many(parsed_records)
    if balance_records:
        await ctx.records.upsert_many(balance_records)
    if custom_records:
        await ctx.records.upsert_many(custom_records)

    has_income = bool(
        balance_records
        or _str(profile.get("income_source"))
        or any(_str(r.payload.get("tx_type")) == "income" for r in parsed_records)
    )
    has_dates = bool("date" in col_spec)

    profile["status"] = "ok"
    profile["status_message"] = ""
    profile["sheet_name"] = synced_tabs[-1]
    profile["synced_tabs"] = synced_tabs
    profile["has_income"] = has_income
    profile["has_dates"] = has_dates
    profile["known_categories"] = sorted(categories)[:40]
    profile["known_accounts"] = sorted(accounts)[:20]
    await _save_profile(ctx, profile, now)
    return {"status": "ok", "synced_count": len(parsed_records), "synced_tabs": synced_tabs}


def _profile_matches_config(ctx: ExtensionContext, profile: dict[str, object] | None) -> bool:
    if not profile:
        return False
    cfg_url = _str(ctx.config.get("spreadsheet_url"))
    if not cfg_url:
        return True
    cfg_id, _ = _parse_sheet_url(cfg_url)
    return bool(cfg_id and cfg_id == _str(profile.get("spreadsheet_id")))


def _filter_period(
    records: list[ExtensionRecord], period: str, now: datetime
) -> list[ExtensionRecord]:
    key = period.strip().lower().replace(" ", "_")
    if key in ("all", "all_time"):
        return records
    if key in ("30d", "last_30_days"):
        return [r for r in records if r.occurred_at >= now - timedelta(days=30)]
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return [r for r in records if r.occurred_at >= month_start]


def _totals(
    records: list[ExtensionRecord],
) -> tuple[float, float, float, float, float, dict[str, float]]:
    inc = exp = fut = inv = 0.0
    by_cat: dict[str, float] = defaultdict(float)
    for rec in records:
        t = _str(rec.payload.get("tx_type"), "expense")
        signed = _float(rec.payload.get("signed_amount"))
        if t == "investment":
            inv += -signed
        elif t == "income":
            inc += signed
        elif t == "future":
            fut += -signed
            by_cat[_str(rec.payload.get("category"), "Uncategorized")] += -signed
        else:
            exp += -signed
            by_cat[_str(rec.payload.get("category"), "Uncategorized")] += -signed
    return (
        round(inc, 2),
        round(exp, 2),
        round(fut, 2),
        round(inv, 2),
        round(inc - exp - inv, 2),
        {k: round(v, 2) for k, v in by_cat.items() if v > 0.005},
    )


def _widget_state(
    ctx: ExtensionContext, profile: dict[str, object] | None
) -> tuple[str, str, str, str]:
    cfg_url = _str(ctx.config.get("spreadsheet_url"))
    prof_url = _str(profile.get("spreadsheet_url")) if profile else ""
    url = cfg_url or prof_url
    sources, bal = _profile_sources(profile) if profile else ([], "")
    if profile and _profile_matches_config(ctx, profile) and (sources or bal):
        return (
            _str(profile.get("status"), "ok"),
            url,
            _str(profile.get("spreadsheet_title"), "Finance Sheet"),
            _str(profile.get("sheet_name")),
        )
    if url:
        return "unmapped", url, _str(profile.get("spreadsheet_title")) if profile else "", ""
    return "unconfigured", "", "", ""


@sync
async def sync_finance(ctx: ExtensionContext, now: datetime) -> None:
    token = await ctx.oauth.access_token()
    if not token:
        return
    profile = await _load_profile(ctx)
    if profile and _profile_matches_config(ctx, profile):
        sources, bal = _profile_sources(profile)
        if sources or bal:
            await _sync_from_map(ctx, token, profile, now)


@summarize
async def summarize_finance(ctx: ExtensionContext, now: datetime) -> WorldStateSlice:
    profile = await _load_profile(ctx)
    status, url, title, tab = _widget_state(ctx, profile)
    if status == "unconfigured":
        return WorldStateSlice(
            summary="Finance Sheet is enabled, but no Google Sheet is linked yet.",
            metrics={"connected": False},
        )
    if status == "unmapped":
        return WorldStateSlice(
            summary=(
                f"Finance Sheet ({url}) is linked but not mapped yet. "
                "Use ext_finance_inspect_sheet and ext_finance_save_sheet_map."
            ),
            metrics={"connected": True, "mapped": False},
        )
    if status == "needs_review":
        return WorldStateSlice(
            summary=(
                f"Finance Sheet '{title}' ({tab}) structure changed. "
                "Re-map with ext_finance_inspect_sheet and ext_finance_save_sheet_map."
            ),
            metrics={"connected": True, "needs_review": True},
        )
    sym = _currency(ctx, profile)
    records = _filter_period(
        await ctx.records.query(record_type=TX_RECORD_TYPE, limit=1500), "Month", now
    )
    inc, exp, fut, inv, free, by_cat = _totals(records)
    bal_snaps = _filter_period(
        await ctx.records.query(record_type=BAL_RECORD_TYPE, limit=20), "Month", now
    )
    if bal_snaps:
        snap = bal_snaps[0].payload
        inc = _float(snap.get("income"), inc)
        exp = _float(snap.get("expense"), exp)
        inv = _float(snap.get("invested"), inv)
        free = _float(snap.get("free_balance"), free)
    top = ", ".join(
        f"{k} ({_fmt_money(v, sym)})"
        for k, v in sorted(by_cat.items(), key=lambda p: p[1], reverse=True)[:3]
    )
    has_income = bool(profile.get("has_income", True)) if profile else True
    if has_income:
        summary = (
            f"Finance '{title}' [{tab}] this month: in {_fmt_money(inc, sym)}, "
            f"out {_fmt_money(exp, sym)}, future/credit {_fmt_money(fut, sym)}, "
            f"invested {_fmt_money(inv, sym)}, free {_fmt_money(free, sym)}."
        )
    else:
        summary = f"Finance '{title}' [{tab}] this month: spent {_fmt_money(exp + fut, sym)}."
    if top:
        summary += f" Top spending: {top}."
    custom_recs = await ctx.records.query(record_type=CUSTOM_RECORD_TYPE, limit=20)
    for crec in custom_recs:
        sec = _str(crec.payload.get("section"))
        raw_items = crec.payload.get("items")
        if sec and isinstance(raw_items, list):
            pairs = [
                f"{_str(it.get('label'))}: {_str(it.get('value'))}"
                for it in raw_items[:6]
                if isinstance(it, dict) and _str(it.get("label"))
            ]
            if pairs:
                summary += f" {sec}: {', '.join(pairs)}."
    conn_note = _str(profile.get("connections_note")) if profile else ""
    if conn_note:
        summary += f" Notes: {conn_note}"
    return WorldStateSlice(
        summary=summary,
        metrics={
            "connected": True,
            "mapped": True,
            "has_income": has_income,
            "month_income": inc,
            "month_expense": exp,
            "month_future": fut,
            "month_invested": inv,
            "month_free": free,
        },
    )


@widget("finance.balance")
async def widget_balance(
    ctx: ExtensionContext, widget_config: dict[str, object], now: datetime
) -> dict[str, object]:
    profile = await _load_profile(ctx)
    sym = _currency(ctx, profile)
    period = _str(widget_config.get("period"), "Month")
    status, url, title, tab = _widget_state(ctx, profile)
    filtered = _filter_period(
        await ctx.records.query(record_type=TX_RECORD_TYPE, limit=1500), period, now
    )
    inc, exp, fut, inv, free, _ = _totals(filtered)

    bal_snaps = _filter_period(
        await ctx.records.query(record_type=BAL_RECORD_TYPE, limit=50), period, now
    )
    if bal_snaps:
        inc = round(sum(_float(b.payload.get("income")) for b in bal_snaps), 2)
        exp = round(sum(_float(b.payload.get("expense")) for b in bal_snaps), 2)
        inv = round(sum(_float(b.payload.get("invested")) for b in bal_snaps), 2)
        free = round(sum(_float(b.payload.get("free_balance")) for b in bal_snaps), 2)

    has_income = bool(bal_snaps or inc > 0 or (profile and bool(profile.get("has_income", False))))
    spend_ratio = round((exp / inc) * 100.0, 1) if (has_income and inc > 0) else None
    savings_rate = round(((inc - exp) / inc) * 100.0) if (has_income and inc > 0) else None
    has_data = (len(filtered) > 0 or len(bal_snaps) > 0) and status in ("ok", "needs_review")
    return {
        "status": status,
        "status_message": _str(profile.get("status_message")) if profile else "",
        "spreadsheet_url": url,
        "spreadsheet_title": title,
        "sheet_name": tab,
        "has_data": has_data,
        "has_income": has_income,
        "period": period,
        "currency_symbol": sym,
        "net": free,
        "income": inc,
        "expense": exp,
        "future": fut,
        "invested": inv,
        "net_formatted": _fmt_money(free, sym),
        "income_formatted": _fmt_money(inc, sym),
        "expense_formatted": _fmt_money(exp, sym),
        "future_formatted": _fmt_money(fut, sym),
        "invested_formatted": _fmt_money(inv, sym),
        "spend_ratio": spend_ratio,
        "savings_rate": savings_rate,
        "transaction_count": len(filtered),
        "known_categories": _str_list(profile.get("known_categories"))[:6] if profile else [],
    }


@widget("finance.highlights")
async def widget_highlights(
    ctx: ExtensionContext, widget_config: dict[str, object], now: datetime
) -> dict[str, object]:
    _ = (widget_config, now)
    profile = await _load_profile(ctx)
    url = _str(profile.get("spreadsheet_url")) if profile else ""
    style = (
        _str(profile.get("highlight_style"), "summary_breakdown")
        if profile
        else "summary_breakdown"
    )
    kpi_labels = [
        _norm(k)
        for k in (_str(profile.get("highlight_kpis")) if profile else "").split(",")
        if _norm(k)
    ]
    custom_recs = await ctx.records.query(record_type=CUSTOM_RECORD_TYPE, limit=20)
    sections: list[dict[str, object]] = []
    for rec in custom_recs:
        sec = _str(rec.payload.get("section"), "Highlight")
        raw_items = rec.payload.get("items")
        if not isinstance(raw_items, list):
            continue
        kpis: list[dict[str, object]] = []
        items: list[dict[str, object]] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            label = _str(entry.get("label"))
            val = _str(entry.get("value"))
            if not label or not val:
                continue
            item_obj: dict[str, object] = {
                "label": label,
                "value": val,
                "numeric": entry.get("numeric"),
                "detail": _str(entry.get("detail")),
            }
            is_kpi = (_norm(label) in kpi_labels) if kpi_labels else bool(entry.get("is_formula"))
            if is_kpi:
                kpis.append(item_obj)
            else:
                items.append(item_obj)
        if kpi_labels and len(kpis) > 1:
            kpis.sort(
                key=lambda it: (
                    kpi_labels.index(_norm(_str(it.get("label"))))
                    if _norm(_str(it.get("label"))) in kpi_labels
                    else 99
                )
            )
        items.sort(key=lambda it: abs(_float(it.get("numeric"), 0.0)), reverse=True)
        if kpis or items:
            sections.append({"name": sec, "kpis": kpis[:4], "items": items[:12]})
    return {
        "style": style,
        "sections": sections,
        "spreadsheet_url": url,
    }


@widget("finance.by_category")
async def widget_by_category(
    ctx: ExtensionContext, widget_config: dict[str, object], now: datetime
) -> BreakdownWidget:
    profile = await _load_profile(ctx)
    sym = _currency(ctx, profile)
    group_by = _str(widget_config.get("group_by"), "Category").lower()
    filtered = _filter_period(
        await ctx.records.query(record_type=TX_RECORD_TYPE, limit=1500), "Month", now
    )
    totals: dict[str, float] = defaultdict(float)
    for rec in filtered:
        t = _str(rec.payload.get("tx_type"), "expense")
        amt = -_float(rec.payload.get("signed_amount"))
        if group_by == "investments":
            if t != "investment":
                continue
            key = _str(rec.payload.get("category")) or _str(
                rec.payload.get("description"), "Investment"
            )
        elif group_by == "future":
            if t != "future":
                continue
            key = _str(rec.payload.get("category"), "Uncategorized")
        else:
            if t not in ("expense", "future"):
                continue
            key = (
                _str(rec.payload.get("account"), "Unassigned")
                if group_by == "account"
                else _str(rec.payload.get("category"), "Uncategorized")
            )
        totals[key] += amt
    positive_totals = {k: round(v, 2) for k, v in totals.items() if v > 0.005}
    total = round(sum(positive_totals.values()), 2)
    if not positive_totals or total <= 0:
        return BreakdownWidget(items=[], empty_message=f"No {group_by} recorded this month yet.")
    ranked = sorted(positive_totals.items(), key=lambda p: p[1], reverse=True)[:6]
    max_val = max(total, ranked[0][1], 1.0)
    return BreakdownWidget(
        items=[
            BreakdownItem(
                label=k,
                value=round(v, 2),
                max_value=round(max_val, 2),
                display_value=f"{round((v / total) * 100)}% · {_fmt_money(v, sym)}",
                tone=(
                    "lavender"
                    if group_by == "investments"
                    else "warm"
                    if group_by == "future"
                    else BREAKDOWN_TONES[i % 4]
                ),
            )
            for i, (k, v) in enumerate(ranked)
        ]
    )


@widget("finance.cashflow")
async def widget_cashflow(
    ctx: ExtensionContext, widget_config: dict[str, object], now: datetime
) -> ChartWidget:
    profile = await _load_profile(ctx)
    sym = _currency(ctx, profile)
    view = _str(widget_config.get("view"), "Monthly").lower()
    records = await ctx.records.query(record_type=TX_RECORD_TYPE, limit=1500)
    bal_snaps = await ctx.records.query(record_type=BAL_RECORD_TYPE, limit=50)
    if not records and not bal_snaps:
        return ChartWidget(
            chart_type="line" if view == "pace" else "bar",
            labels=[],
            series=[],
            empty_message="Sync your finance sheet to view cashflow.",
        )

    if view == "pace":
        has_dates = bool(profile.get("has_dates", False)) if profile else False
        if not has_dates:
            return ChartWidget(
                chart_type="line",
                labels=[],
                series=[],
                empty_message="Add a date column to your sheet to track daily spending pace.",
            )
        m_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        prev_end = m_start
        prev_start = (m_start - timedelta(days=1)).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        this_d: dict[int, float] = defaultdict(float)
        prev_d: dict[int, float] = defaultdict(float)
        for rec in records:
            if _str(rec.payload.get("tx_type"), "expense") not in ("expense", "future"):
                continue
            amt = -_float(rec.payload.get("signed_amount"))
            if rec.occurred_at >= m_start:
                this_d[rec.occurred_at.day] += amt
            elif prev_start <= rec.occurred_at < prev_end:
                prev_d[rec.occurred_at.day] += amt
        days = sorted({1, *range(5, max(1, now.day) + 1, 5), max(1, now.day)})
        t_vals = [round(sum(v for d, v in this_d.items() if d <= day), 2) for day in days]
        p_vals = [round(sum(v for d, v in prev_d.items() if d <= day), 2) for day in days]
        delta = t_vals[-1] - p_vals[-1]
        summary = (
            f"{_fmt_money(abs(delta), sym)} {'above' if delta > 0 else 'below'} last month's pace"
            if p_vals[-1] > 0
            else f"Month-to-date spend: {_fmt_money(t_vals[-1], sym)}"
        )
        return ChartWidget(
            chart_type="line",
            labels=[f"D{d}" for d in days],
            series=[
                ChartSeries(name="This month", values=t_vals, tone="warm"),
                ChartSeries(name="Last month", values=p_vals, tone="lavender"),
            ],
            summary=summary,
            value_prefix=sym,
        )

    m_inc: dict[str, float] = defaultdict(float)
    m_exp: dict[str, float] = defaultdict(float)
    m_free: dict[str, float] = {}
    if bal_snaps:
        for b in bal_snaps:
            mk = b.occurred_at.strftime("%Y-%m")
            m_inc[mk] += _float(b.payload.get("income"))
            m_exp[mk] += _float(b.payload.get("expense"))
            m_free[mk] = round(m_free.get(mk, 0.0) + _float(b.payload.get("free_balance")), 2)
    else:
        for rec in records:
            t = _str(rec.payload.get("tx_type"), "expense")
            if t in ("investment", "future"):
                continue
            mk = rec.occurred_at.strftime("%Y-%m")
            signed = _float(rec.payload.get("signed_amount"))
            if t == "income":
                m_inc[mk] += signed
            else:
                m_exp[mk] += -signed
    months = sorted(set(m_inc) | set(m_exp))[-6:]
    incomes = [round(m_inc[m], 2) for m in months]
    expenses = [round(m_exp[m], 2) for m in months]
    has_income = any(v > 0 for v in incomes) or bool(bal_snaps)
    if has_income:
        latest_free = (
            m_free[months[-1]]
            if (months and months[-1] in m_free)
            else ((incomes[-1] - expenses[-1]) if months else 0.0)
        )
        return ChartWidget(
            chart_type="bar",
            labels=[datetime.strptime(m, "%Y-%m").strftime("%b") for m in months],
            series=[
                ChartSeries(name="Income", values=incomes, tone="positive"),
                ChartSeries(name="Expenses", values=expenses, tone="warm"),
            ],
            summary=f"Latest month free: {_fmt_money(latest_free, sym)}",
            value_prefix=sym,
        )
    latest_exp = expenses[-1] if expenses else 0.0
    return ChartWidget(
        chart_type="bar",
        labels=[datetime.strptime(m, "%Y-%m").strftime("%b") for m in months],
        series=[ChartSeries(name="Spent", values=expenses, tone="warm")],
        summary=f"Latest month spent: {_fmt_money(latest_exp, sym)}",
        value_prefix=sym,
    )


@widget("finance.recent")
async def widget_recent(
    ctx: ExtensionContext, widget_config: dict[str, object], now: datetime
) -> ListWidget:
    _ = now
    profile = await _load_profile(ctx)
    sym = _currency(ctx, profile)
    url = _str(profile.get("spreadsheet_url")) if profile else ""
    has_dates = bool(profile.get("has_dates", False)) if profile else False
    mode = _str(widget_config.get("filter"), "All").lower()
    col_spec = _parse_columns_spec(_str(profile.get("columns"))) if profile else {}
    pending_norm = _norm(col_spec.get("pending_val", ""))
    all_recs = await ctx.records.query(record_type=TX_RECORD_TYPE, limit=500)
    all_recs.sort(
        key=lambda r: (r.occurred_at, _int(r.payload.get("row_number"))),
        reverse=True,
    )
    items: list[ListItem] = []
    for rec in all_recs:
        t = _str(rec.payload.get("tx_type"), "expense")
        st = _str(rec.payload.get("status"))
        is_pend = bool(st and pending_norm and pending_norm in _norm(st))
        if mode == "expenses" and t != "expense":
            continue
        if mode == "future" and t != "future":
            continue
        if mode == "income" and t != "income":
            continue
        if mode == "investments" and t != "investment":
            continue
        if mode == "pending" and not is_pend:
            continue
        cat = _str(rec.payload.get("category"), "Uncategorized")
        acct = _str(rec.payload.get("account"))
        when_label = (
            rec.occurred_at.strftime("%b %d") if has_dates else _str(rec.payload.get("sheet_name"))
        )
        sub = " · ".join(p for p in (when_label, acct) if p)
        tone: Literal["neutral", "positive", "warm", "danger"] = (
            "warm"
            if (is_pend or t in ("investment", "future"))
            else "positive"
            if t == "income"
            else "neutral"
        )
        items.append(
            ListItem(
                id=rec.external_id,
                title=_str(rec.payload.get("description"), cat),
                subtitle=sub,
                badge=cat,
                badge_tone=tone,
                meta=_fmt_money(_float(rec.payload.get("signed_amount")), sym),
                href=url or None,
            )
        )
        if len(items) >= 12:
            break
    return ListWidget(items=items, empty_message="No matching transactions synced yet.")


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
        "(comma-separated row labels to feature as hero KPIs in Sheet Highlights), and "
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
    sym = _currency(ctx, profile)
    return {
        "saved": True,
        "sheet_name": tab,
        "cell": written_cell,
        "amount": _fmt_money(signed_in if tx_type == "income" else -signed_in, sym),
        "tx_type": tx_type,
    }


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
