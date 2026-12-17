from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.extensions import load_extension_from_dir
from ai_companion.adapters.settings import REPO_ROOT, Settings
from ai_companion.domain.sdk import BreakdownWidget, ChartWidget, ListWidget
from ai_companion.entrypoints.api import create_app

from .fakes import _FakeLedgerHttp, _FakeMatrixHttp, _StubContext


@pytest.mark.asyncio
async def test_finance_extension_api_catalog_and_oauth(tmp_path: Path) -> None:
    db_file = (tmp_path / "finance.db").as_posix()
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        extensions_root_dir=(REPO_ROOT / "extensions").as_posix(),
        encryption_key_file=(tmp_path / ".key").as_posix(),
        oauth_google_client_id="g-cid",
        oauth_google_client_secret="g-csec",
        gemini_key="",
        gemini_api_key="",
    )
    app = create_app(settings, enable_scheduler=False)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": "finance@example.com",
                "display_name": "Finance User",
                "password": "password1234",
            },
        )
        assert reg.status_code == 201

        catalog = (await client.get("/api/extensions")).json()
        fin_ext = next((item for item in catalog if item["manifest"]["id"] == "finance"), None)
        assert fin_ext is not None
        assert fin_ext["oauth_configured"] is True
        assert (await client.get("/api/extensions/finance/assets/icon.png")).status_code == 200

        sheet_url = (
            "https://docs.google.com/spreadsheets/d/"
            "1hKRuVaFiaTRrr3u8hNhGmfBsZNYowiRtQovgTKWKI40/edit?usp=sharing"
        )
        cfg_res = await client.put(
            "/api/extensions/finance/config",
            json={"enabled": True, "config": {"spreadsheet_url": sheet_url}},
        )
        assert cfg_res.status_code == 200
        overview_res = await client.post(
            "/api/extensions/finance/widgets/finance.balance/data",
            json={},
        )
        assert overview_res.status_code == 200
        assert overview_res.json()["payload"]["status"] == "unmapped"

        oauth_res = await client.get("/api/extensions/finance/oauth/start", follow_redirects=False)
        assert oauth_res.status_code == 302
        assert "auth%2Fspreadsheets" in oauth_res.headers["location"]


@pytest.mark.asyncio
async def test_finance_flat_ledger_and_drift_detection() -> None:
    loaded = load_extension_from_dir(REPO_ROOT / "extensions" / "finance")
    tools = {t.schema.name: t.handler for t in loaded.tools}
    http = _FakeLedgerHttp()
    ctx = _StubContext(http=http)
    sheet_url = "https://docs.google.com/spreadsheets/d/flat-ledger/edit"

    saved = await tools["ext_finance_save_sheet_map"](
        ctx,
        spreadsheet_url=sheet_url,
        expense_source="A3:E",
        columns=(
            "date=Data,desc=Descrição,category=Categoria,type=Tipo,"
            "amount=Valor,income_val=Receita,expense_val=Despesa"
        ),
        sheet_name="Dezembro",
    )
    assert isinstance(saved, dict)
    assert saved["saved"] is True
    assert saved["synced_count"] == 3

    balance = await loaded.widget_handlers["finance.balance"](ctx, {"period": "Month"}, ctx.now())
    assert isinstance(balance, dict)
    assert balance["net_formatted"] == "R$ 4,919.50"
    assert balance["savings_rate"] == 98

    recent_dated = await loaded.widget_handlers["finance.recent"](ctx, {"filter": "All"}, ctx.now())
    assert isinstance(recent_dated, ListWidget)
    assert recent_dated.items[0].title == "Uber"
    assert recent_dated.items[0].subtitle == "Dec 10"

    added = await tools["ext_finance_add_entry"](
        ctx,
        description="Café",
        amount=18.5,
        tx_type="expense",
        category="Alimentação",
    )
    assert isinstance(added, dict)
    assert added["saved"] is True
    appended_vals = http.appended[-1].get("values")
    assert isinstance(appended_vals, list)
    assert isinstance(appended_vals[0], list)
    assert appended_vals[0][1] == "Café"
    assert appended_vals[0][3] == "Despesa"

    # Simulate header drift
    http.header_row = ["Data", "Item", "Categoria", "Conta", "Valor"]
    assert loaded.sync_handler is not None
    await loaded.sync_handler(ctx, ctx.now())
    ov = await loaded.widget_handlers["finance.balance"](ctx, {}, ctx.now())
    assert isinstance(ov, dict)
    assert ov["status"] == "needs_review"

    blocked = await tools["ext_finance_add_entry"](ctx, description="Blocked", amount=10.0)
    assert isinstance(blocked, dict)
    assert "error" in blocked


@pytest.mark.asyncio
async def test_finance_monthly_tabs_matrix_and_investments() -> None:
    loaded = load_extension_from_dir(REPO_ROOT / "extensions" / "finance")
    tools = {t.schema.name: t.handler for t in loaded.tools}
    http = _FakeMatrixHttp()
    ctx = _StubContext(http=http)
    sheet_url = "https://docs.google.com/spreadsheets/d/matrix-2026/edit?usp=sharing"

    inspected = await tools["ext_finance_inspect_sheet"](ctx, spreadsheet_url=sheet_url)
    assert isinstance(inspected, dict)
    assert inspected["detected_monthly_tabs"] == ["Novembro", "Dezembro"]
    assert isinstance(inspected["formula_links"], list)
    assert any("X4+X5" in str(link) for link in inspected["formula_links"])

    saved = await tools["ext_finance_save_sheet_map"](
        ctx,
        spreadsheet_url=sheet_url,
        tab_mode="monthly_tabs",
        income_source="Renda",
        expense_source="Débito",
        future_source="Crédito",
        investment_source="Investimentos",
        balance_source="Balanço Mensal",
        balance_income_label="Renda",
        balance_investment_label="Investimentos",
        balance_free_label="Livre",
        note_column_header="Descrição",
        columns="desc=Nome,amount=Valor,category=Categoria",
        extra_sources="Compartilhado Casa",
        highlight_style="summary_breakdown",
        highlight_kpis="Sua Parte",
        connections_note="Compartilhado Casa feeds Casa",
    )
    assert isinstance(saved, dict)
    assert saved["saved"] is True
    assert saved["synced_tabs"] == ["Novembro", "Dezembro"]
    # 8 real entries (including -R$ 20,00 refund; =SUM rows in Renda and Débito must be skipped)
    assert saved["synced_count"] == 8

    # Negative entry (-R$ 20,00) in Débito Mercado must subtract from total (100 + 30 - 20 = 110)
    cat_breakdown = await loaded.widget_handlers["finance.by_category"](
        ctx, {"group_by": "Category"}, ctx.now()
    )
    assert isinstance(cat_breakdown, BreakdownWidget)
    cat_vals = {item.label: item.value for item in cat_breakdown.items}
    assert cat_vals["Mercado"] == 110.0
    assert cat_vals["Lazer"] == 50.0

    balance = await loaded.widget_handlers["finance.balance"](ctx, {"period": "Month"}, ctx.now())
    assert isinstance(balance, dict)
    assert balance["income_formatted"] == "R$ 4,891.10"
    assert balance["expense_formatted"] == "R$ 4,361.51"
    assert balance["invested_formatted"] == "R$ 205.31"
    assert balance["future_formatted"] == "R$ 150.00"
    assert balance["net_formatted"] == "R$ 324.28"

    # Row-insertion resilience: shift sections down by 10 rows and re-sync without re-mapping
    http.row_shift = 10
    assert loaded.sync_handler is not None
    await loaded.sync_handler(ctx, ctx.now())
    balance_after_shift = await loaded.widget_handlers["finance.balance"](
        ctx, {"period": "Month"}, ctx.now()
    )
    assert isinstance(balance_after_shift, dict)
    assert balance_after_shift["invested_formatted"] == "R$ 205.31"
    assert balance_after_shift["net_formatted"] == "R$ 324.28"
    assert balance_after_shift["future_formatted"] == "R$ 150.00"
    http.row_shift = 0

    acct_breakdown = await loaded.widget_handlers["finance.by_category"](
        ctx, {"group_by": "Account"}, ctx.now()
    )
    assert isinstance(acct_breakdown, BreakdownWidget)
    assert [i.label for i in acct_breakdown.items] == ["Crédito", "Débito"]

    future_breakdown = await loaded.widget_handlers["finance.by_category"](
        ctx, {"group_by": "Future"}, ctx.now()
    )
    assert isinstance(future_breakdown, BreakdownWidget)
    assert [i.label for i in future_breakdown.items] == ["Mercado", "Lazer"]

    inv_breakdown = await loaded.widget_handlers["finance.by_category"](
        ctx, {"group_by": "Investments"}, ctx.now()
    )
    assert isinstance(inv_breakdown, BreakdownWidget)
    assert [i.label for i in inv_breakdown.items] == ["Tesouro Direto"]

    cashflow = await loaded.widget_handlers["finance.cashflow"](ctx, {"view": "Monthly"}, ctx.now())
    assert isinstance(cashflow, ChartWidget)
    assert cashflow.labels == ["Nov", "Dec"]
    assert cashflow.summary == "Latest month free: R$ 324.28"
    assert cashflow.value_prefix == "R$"

    pace = await loaded.widget_handlers["finance.cashflow"](ctx, {"view": "Pace"}, ctx.now())
    assert isinstance(pace, ChartWidget)
    assert pace.series == []

    highlights = await loaded.widget_handlers["finance.highlights"](ctx, {}, ctx.now())
    assert isinstance(highlights, dict)
    assert highlights["style"] == "summary_breakdown"
    hl_sections = highlights["sections"]
    assert isinstance(hl_sections, list) and len(hl_sections) == 1
    first_sec = hl_sections[0]
    assert isinstance(first_sec, dict)
    assert first_sec["name"] == "Compartilhado Casa"
    assert [k["label"] for k in first_sec["kpis"]] == ["Sua Parte"]
    assert [it["label"] for it in first_sec["items"]] == ["Luz", "Agua"]

    assert loaded.summarize_handler is not None
    world = await loaded.summarize_handler(ctx, ctx.now())
    assert "Compartilhado Casa" in world.summary

    recent_fut = await loaded.widget_handlers["finance.recent"](
        ctx, {"filter": "Future"}, ctx.now()
    )
    assert isinstance(recent_fut, ListWidget)
    assert len(recent_fut.items) == 3
    assert (recent_fut.items[0].subtitle or "").startswith("Dezembro")

    recent_inv = await loaded.widget_handlers["finance.recent"](
        ctx, {"filter": "Investments"}, ctx.now()
    )
    assert isinstance(recent_inv, ListWidget)
    assert len(recent_inv.items) == 1

    # Write into Crédito Lazer + Descrição (row 5) via PUT
    added_fut = await tools["ext_finance_add_entry"](
        ctx,
        description="Show",
        amount=120.0,
        tx_type="future",
        category="Lazer",
        account="Crédito",
    )
    assert isinstance(added_fut, dict)
    assert added_fut["saved"] is True
    assert added_fut["cell"] == "G5,H5"
    assert any("'Dezembro'!G5" in u for u, _ in http.put_calls)
    assert any("'Dezembro'!H5" in u for u, _ in http.put_calls)

    # Write into bounded Investimentos table even when Dezembro has 0 investment rows
    http.empty_dec_investments = True
    added_inv = await tools["ext_finance_add_entry"](
        ctx,
        description="NVDC34",
        amount=205.31,
        tx_type="investment",
        category="Renda Variável",
    )
    assert isinstance(added_inv, dict)
    assert added_inv["saved"] is True
    assert added_inv["cell"] == "R4:U4"
    assert any("'Dezembro'!R4:U4" in u for u, _ in http.put_calls)
    last_put_vals = http.put_calls[-1][1].get("values")
    assert last_put_vals == [["NVDC34", 205.31, "Renda Variável", ""]]

    # Negative reimbursement write preserves sign
    added_refund = await tools["ext_finance_add_entry"](
        ctx,
        description="Estorno",
        amount=-25.0,
        tx_type="expense",
        category="Mercado",
    )
    assert isinstance(added_refund, dict)
    assert added_refund["saved"] is True
    assert http.put_calls[-1][1].get("values") == [[-25.0]]


@pytest.mark.asyncio
async def test_finance_minimal_purchases_only_degrades_gracefully() -> None:
    loaded = load_extension_from_dir(REPO_ROOT / "extensions" / "finance")
    tools = {t.schema.name: t.handler for t in loaded.tools}
    http = _FakeLedgerHttp()
    http.header_row = ["Item", "Valor"]
    http.data_rows = [["Padaria", "R$ 48,50"], ["Uber", "R$ 32,00"]]
    ctx = _StubContext(http=http)
    sheet_url = "https://docs.google.com/spreadsheets/d/minimal-purchases/edit"

    saved = await tools["ext_finance_save_sheet_map"](
        ctx,
        spreadsheet_url=sheet_url,
        expense_source="A3:B",
        sheet_name="Dezembro",
    )
    assert isinstance(saved, dict)
    assert saved["saved"] is True
    assert saved["synced_count"] == 2

    overview = await loaded.widget_handlers["finance.balance"](ctx, {"period": "Month"}, ctx.now())
    assert isinstance(overview, dict)
    assert overview["has_income"] is False
    assert overview["expense_formatted"] == "R$ 80.50"

    trend = await loaded.widget_handlers["finance.cashflow"](ctx, {"view": "Monthly"}, ctx.now())
    assert isinstance(trend, ChartWidget)
    assert [s.name for s in trend.series] == ["Spent"]
    assert trend.summary == "Latest month spent: R$ 80.50"
