from datetime import datetime
from typing import Literal

from ai_companion.domain.sdk import RecordInput

from .sheets_api import (
    BAL_RECORD_TYPE,
    CUSTOM_RECORD_TYPE,
    TxType,
    _idx_to_col,
    _make_tx,
    _norm,
    _parse_a1_range,
    _parse_amount,
    _parse_date,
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
