from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from httpx import ASGITransport, AsyncClient

from ai_companion.adapters.extensions import load_extension_from_dir
from ai_companion.adapters.settings import REPO_ROOT, Settings
from ai_companion.domain.sdk import (
    BreakdownWidget,
    ChartWidget,
    ExtensionHttpClient,
    ExtensionRecord,
    HttpResponse,
    ListWidget,
    RecordInput,
)
from ai_companion.entrypoints.api import create_app


@dataclass
class _StubOAuth:
    token: str | None = "test-google-token"

    async def access_token(self) -> str | None:
        return self.token

    async def is_connected(self) -> bool:
        return bool(self.token)


@dataclass
class _StubSecrets:
    values: dict[str, str] = field(default_factory=dict)

    async def get(self, key: str) -> str | None:
        return self.values.get(key)


@dataclass
class _StubCompanion:
    states: list[tuple[str, str | None]] = field(default_factory=list)

    async def set_state(self, state_id: str, *, perch: str | None = None) -> None:
        self.states.append((state_id, perch))


@dataclass
class _StubRecords:
    rows: dict[str, ExtensionRecord] = field(default_factory=dict)

    async def upsert(self, record: RecordInput) -> ExtensionRecord:
        stored = ExtensionRecord(
            id=f"rec-{len(self.rows) + 1}",
            user_id="u1",
            extension_id="finance",
            record_type=record.record_type,
            external_id=record.external_id,
            occurred_at=record.occurred_at,
            payload=dict(record.payload),
            synced_at=datetime.now(UTC),
        )
        self.rows[record.external_id] = stored
        return stored

    async def upsert_many(self, records: list[RecordInput]) -> int:
        for item in records:
            await self.upsert(item)
        return len(records)

    async def delete(self, external_id: str) -> bool:
        return self.rows.pop(external_id, None) is not None

    async def query(
        self,
        *,
        record_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 50,
    ) -> list[ExtensionRecord]:
        matched = [
            rec
            for rec in self.rows.values()
            if (record_type is None or rec.record_type == record_type)
            and (since is None or rec.occurred_at >= since)
            and (until is None or rec.occurred_at <= until)
        ]
        matched.sort(key=lambda r: r.occurred_at, reverse=True)
        return matched[:limit]


@dataclass
class _StubContext:
    http: ExtensionHttpClient
    records: _StubRecords = field(default_factory=_StubRecords)
    secrets: _StubSecrets = field(default_factory=_StubSecrets)
    oauth: _StubOAuth = field(default_factory=_StubOAuth)
    companion: _StubCompanion = field(default_factory=_StubCompanion)
    config: dict[str, object] = field(default_factory=dict)
    user_id: str = "u1"
    extension_id: str = "finance"
    fixed_now: datetime = field(default_factory=lambda: datetime(2026, 12, 16, 12, 0, tzinfo=UTC))

    def now(self) -> datetime:
        return self.fixed_now


class _FakeLedgerHttp:
    def __init__(self) -> None:
        self.header_row: list[object] = ["Data", "Descrição", "Categoria", "Tipo", "Valor"]
        self.data_rows: list[list[object]] = [
            ["01/12/2026", "Salário", "Trabalho", "Receita", "R$ 5.000,00"],
            ["05/12/2026", "Almoço Padaria", "Alimentação", "Despesa", "R$ 48,50"],
            ["10/12/2026", "Uber", "Transporte", "Despesa", "R$ 32,00"],
        ]
        self.appended: list[dict[str, object]] = []

    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> HttpResponse:
        _ = (headers, params)
        decoded = unquote(url)
        if "/values/" not in decoded:
            return HttpResponse(
                status_code=200,
                text="",
                json_data={
                    "properties": {"title": "Minhas Finanças 2026"},
                    "sheets": [{"properties": {"sheetId": 1, "title": "Dezembro", "index": 0}}],
                },
            )
        return HttpResponse(
            status_code=200,
            text="",
            json_data={"values": [[], [], self.header_row, *self.data_rows]},
        )

    async def post(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        _ = (url, headers)
        self.appended.append(json_body or {})
        return HttpResponse(status_code=200, text="", json_data={})

    async def put(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        _ = (url, headers, json_body)
        return HttpResponse(status_code=200, text="", json_data={})

    async def patch(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        _ = (url, headers, json_body)
        return HttpResponse(status_code=200, text="", json_data={})

    async def delete(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        _ = (url, headers)
        return HttpResponse(status_code=200, text="", json_data={})


class _FakeMatrixHttp:
    def __init__(self) -> None:
        self.put_calls: list[tuple[str, dict[str, object]]] = []
        self.row_shift: int = 0
        self.empty_dec_investments: bool = False

    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> HttpResponse:
        _ = headers
        decoded = unquote(url)
        if "/values/" not in decoded:
            return HttpResponse(
                status_code=200,
                text="",
                json_data={
                    "properties": {"title": "Gastos 2026"},
                    "sheets": [
                        {"properties": {"sheetId": 100, "title": "Novembro", "index": 0}},
                        {"properties": {"sheetId": 200, "title": "Dezembro", "index": 1}},
                    ],
                },
            )
        is_dec = "Dezembro" in decoded
        is_formula = bool(params and params.get("valueRenderOption") == "FORMULA")
        s = self.row_shift
        grid: list[list[object]] = [["" for _ in range(25)] for _ in range(70)]
        # Crédito tier (row 2 label, row 3 headers, row 4 data)
        grid[1][5] = "Crédito"
        grid[2][5:8] = ["Mercado", "Lazer", "Descrição"]
        grid[1][17] = "Investimentos"
        grid[2][17:21] = ["Nome", "Valor", "Categoria", "Descrição"]
        grid[1][22] = "Compartilhado Casa"
        grid[2][22:24] = ["Conta", "Valor"]
        grid[3][22:24] = ["Agua", "R$ 90,00"]
        grid[4][22:24] = ["Luz", "R$ 150,00"]
        grid[5][22:24] = ["Sua Parte", "=X4+X5" if is_formula else "R$ 120,00"]
        if is_dec:
            grid[3][5:8] = ["R$ 100,00", "R$ 50,00", "Cinema"]
            if not self.empty_dec_investments:
                grid[3][17:21] = ["Tesouro Selic", "R$ 1.000,00", "Tesouro Direto", "Aporte"]
        else:
            grid[3][5:8] = ["R$ 200,00", "", ""]
        # Renda (row 17 label, row 18 headers, row 19 data, row 20 =SUM total)
        grid[16 + s][0] = "Renda"
        grid[17 + s][0:2] = ["Fonte", "Valor"]
        grid[18 + s][0:2] = ["Salário", "R$ 4.891,10" if is_dec else "R$ 4.800,00"]
        grid[19 + s][0:2] = [
            "Total",
            "=SUM(B19:B19)" if is_formula else ("R$ 4.891,10" if is_dec else "R$ 4.800,00"),
        ]
        # Balanço Mensal (row 25 label, rows 26..30 values)
        grid[24 + s][0] = "Balanço Mensal"
        grid[25 + s][0:2] = ["Renda", "R$ 4.891,10" if is_dec else "R$ 4.800,00"]
        grid[26 + s][0:2] = ["Cartão", "R$ 2.476,52" if is_dec else "R$ 1.500,00"]
        grid[27 + s][0:2] = ["Gastos Consolidados", "R$ 1.884,99" if is_dec else "R$ 1.000,00"]
        grid[28 + s][0:2] = ["Investimentos", "R$ 205,31" if is_dec else "R$ 500,00"]
        grid[29 + s][0:2] = ["Livre", "R$ 324,28" if is_dec else "R$ 1.800,00"]
        # Stacked Débito tier (row 41+s label, row 42+s headers, row 43+s data, row 44+s refund)
        grid[40 + s][5] = "Débito"
        grid[41 + s][5:8] = ["Mercado", "Lazer", "Descrição"]
        if is_dec:
            grid[42 + s][5:8] = ["R$ 30,00", "", ""]
            grid[43 + s][5:8] = ["-R$ 20,00", "", ""]
            grid[44 + s][5:8] = ["=SUM(F43:F44)" if is_formula else "R$ 10,00", "", ""]
        return HttpResponse(status_code=200, text="", json_data={"values": grid})

    async def post(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        _ = (url, headers, json_body)
        return HttpResponse(status_code=200, text="", json_data={})

    async def put(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        _ = headers
        self.put_calls.append((unquote(url), json_body or {}))
        return HttpResponse(status_code=200, text="", json_data={})

    async def patch(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        _ = (url, headers, json_body)
        return HttpResponse(status_code=200, text="", json_data={})

    async def delete(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        _ = (url, headers)
        return HttpResponse(status_code=200, text="", json_data={})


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
