from collections import defaultdict
from datetime import datetime, timedelta
from typing import Literal

from ai_companion.domain.sdk import (
    BreakdownItem,
    BreakdownWidget,
    ChartSeries,
    ChartWidget,
    ExtensionContext,
    ListItem,
    ListWidget,
    WorldStateSlice,
    summarize,
    sync,
    widget,
)

from .grid_parser import _parse_columns_spec
from .sheets_api import (
    BAL_RECORD_TYPE,
    BREAKDOWN_TONES,
    CUSTOM_RECORD_TYPE,
    LOG_RECORD_TYPE,
    TX_RECORD_TYPE,
    _currency,
    _float,
    _fmt_money,
    _int,
    _load_profile,
    _norm,
    _str,
    _str_list,
)
from .sync_engine import (
    _filter_period,
    _profile_matches_config,
    _profile_sources,
    _sync_from_map,
    _totals,
    _widget_state,
)


@sync
async def sync_finance(ctx: ExtensionContext, now: datetime) -> None:
    token = await ctx.oauth.access_token()
    if not token:
        return
    profile = await _load_profile(ctx)
    if profile and _profile_matches_config(ctx, profile):
        was_needs_review = bool(profile.get("needs_review"))
        sources, bal = _profile_sources(profile)
        if sources or bal:
            await _sync_from_map(ctx, token, profile, now)
            updated_profile = await _load_profile(ctx)
            if (
                updated_profile is not None
                and bool(updated_profile.get("needs_review"))
                and not was_needs_review
            ):
                await ctx.events.emit(
                    "structure_changed",
                    {
                        "title": _str(updated_profile.get("title")),
                        "tab": _str(updated_profile.get("tab")),
                    },
                )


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
        log_recs = await ctx.records.query(record_type=LOG_RECORD_TYPE, limit=1500)
        pace_recs = log_recs if log_recs else records
        has_dates = bool(log_recs) or (bool(profile.get("has_dates", False)) if profile else False)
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
        for rec in pace_recs:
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
    log_recs = await ctx.records.query(record_type=LOG_RECORD_TYPE, limit=500)
    if log_recs:
        all_recs = log_recs
        has_dates = True
    else:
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
