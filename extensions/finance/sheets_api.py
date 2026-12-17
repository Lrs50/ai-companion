import hashlib
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import quote, urlencode

from ai_companion.domain.sdk import (
    ExtensionContext,
    RecordInput,
    Tone,
    format_http_error,
)

SHEETS_API_BASE = "https://sheets.googleapis.com/v4/spreadsheets"
PROFILE_RECORD_TYPE = "sheet_profile"
PROFILE_EXTERNAL_ID = "profile:active"
TX_RECORD_TYPE = "transaction"
BAL_RECORD_TYPE = "balance_snapshot"
CUSTOM_RECORD_TYPE = "custom_section"
LOG_RECORD_TYPE = "dated_log"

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


async def _append_values(
    ctx: ExtensionContext,
    token: str,
    sheet_id: str,
    tab: str,
    a1: str,
    values: list[list[object]],
) -> str:
    full = f"{_quote_tab(tab)}!{a1}"
    query = urlencode({"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"})
    url = (
        f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}/values/{quote(full, safe='')}:append?{query}"
    )
    resp = await ctx.http.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json_body={"values": values},
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(format_http_error("Google Sheets append failed", resp))
    body = resp.json()
    updates = body.get("updates") if isinstance(body, dict) else None
    updated = _str(updates.get("updatedRange") if isinstance(updates, dict) else "")
    return updated or f"{tab}!{a1}"


def _resolve_sheet_id(
    ctx: ExtensionContext, profile: dict[str, object] | None, spreadsheet_url: str
) -> tuple[str, int | None]:
    raw_url = (
        spreadsheet_url.strip()
        or _str(ctx.config.get("spreadsheet_url"))
        or (_str(profile.get("spreadsheet_url")) if profile else "")
    )
    return _parse_sheet_url(raw_url)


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
