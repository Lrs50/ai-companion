import asyncio
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Literal

from ai_companion.domain.sdk import ExtensionContext, ExtensionRecord, RecordInput

from .grid_parser import (
    _parse_balance_source,
    _parse_columns_spec,
    _parse_custom_source,
    _parse_source_from_grid,
)
from .sheets_api import (
    BAL_RECORD_TYPE,
    CUSTOM_RECORD_TYPE,
    LOG_RECORD_TYPE,
    TX_RECORD_TYPE,
    _fetch_meta,
    _fetch_values,
    _fingerprint,
    _float,
    _idx_to_col,
    _norm,
    _parse_a1_range,
    _parse_month_tab,
    _parse_sheet_url,
    _save_profile,
    _str,
)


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

    mirror_tab = _str(profile.get("mirror_log_tab"))
    log_records: list[RecordInput] = []
    if mirror_tab:
        m_val, m_form = await asyncio.gather(
            _fetch_values(ctx, token, sheet_id, mirror_tab, "A1:Z500", "FORMATTED_VALUE"),
            _fetch_values(ctx, token, sheet_id, mirror_tab, "A1:Z500", "FORMULA"),
        )
        m_width = max((len(r) for r in m_val[:5]), default=0)
        if m_width >= 2:
            m_range = f"A1:{_idx_to_col(m_width - 1)}"
            raw_logs, _ = _parse_source_from_grid(
                grid=m_val,
                formula_grid=m_form,
                source=m_range,
                all_anchors=set(),
                default_type="auto",
                col_spec=col_spec,
                note_header_norm=note_header_norm,
                tab=mirror_tab,
                fallback_dt=now,
                tag="log",
            )
            log_records = [r.model_copy(update={"record_type": LOG_RECORD_TYPE}) for r in raw_logs]
    existing_logs = await ctx.records.query(record_type=LOG_RECORD_TYPE, limit=1500)
    new_log_ids = {r.external_id for r in log_records}
    for old in existing_logs:
        if old.external_id not in new_log_ids:
            await ctx.records.delete(old.external_id)
    if log_records:
        await ctx.records.upsert_many(log_records)

    has_income = bool(
        balance_records
        or _str(profile.get("income_source"))
        or any(_str(r.payload.get("tx_type")) == "income" for r in parsed_records)
    )
    has_dates = bool("date" in col_spec) or bool(log_records)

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
