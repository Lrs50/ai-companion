from urllib.parse import unquote

import pytest

from ai_companion.adapters.extensions import load_extension_from_dir
from ai_companion.adapters.settings import REPO_ROOT
from ai_companion.domain.sdk import ChartWidget, HttpResponse, ListWidget

from .fakes import _FakeMatrixHttp, _StubContext


class _FakeSheetOpsHttp(_FakeMatrixHttp):
    def __init__(self) -> None:
        super().__init__()
        self.extra_tabs: dict[str, list[list[object]]] = {}
        self.post_calls: list[tuple[str, dict[str, object]]] = []

    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> HttpResponse:
        if "/values/" not in url:
            sheets: list[dict[str, object]] = [
                {"properties": {"sheetId": 100, "title": "Novembro", "index": 0}},
                {"properties": {"sheetId": 200, "title": "Dezembro", "index": 1}},
            ]
            for idx, name in enumerate(self.extra_tabs, start=2):
                sheets.append({"properties": {"sheetId": 300 + idx, "title": name, "index": idx}})
            return HttpResponse(
                status_code=200,
                text="",
                json_data={"properties": {"title": "Gastos 2026"}, "sheets": sheets},
            )
        decoded = unquote(url)
        for name, rows in self.extra_tabs.items():
            if f"'{name}'!" in decoded:
                if "!A1:A1" in decoded:
                    cell = [[rows[0][0]]] if rows and rows[0] else []
                    return HttpResponse(status_code=200, text="", json_data={"values": cell})
                if "!Z1:Z1" in decoded:
                    return HttpResponse(status_code=200, text="", json_data={"values": []})
                return HttpResponse(status_code=200, text="", json_data={"values": rows})
        return await super().get(url, headers=headers, params=params)

    async def put(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        resp = await super().put(url, headers=headers, json_body=json_body)
        decoded = unquote(url)
        vals = json_body.get("values") if isinstance(json_body, dict) else None
        if isinstance(vals, list):
            for name in self.extra_tabs:
                if f"'{name}'!" in decoded and "!A1:" in decoded:
                    self.extra_tabs[name] = [list(r) for r in vals if isinstance(r, list)]
        return resp

    async def post(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse:
        _ = headers
        decoded = unquote(url)
        self.post_calls.append((decoded, json_body or {}))
        if ":batchUpdate" in decoded and isinstance(json_body, dict):
            reqs = json_body.get("requests")
            if isinstance(reqs, list):
                for req in reqs:
                    if isinstance(req, dict) and "addSheet" in req:
                        add = req["addSheet"]
                        props = add.get("properties") if isinstance(add, dict) else None
                        title = str(props.get("title", "")) if isinstance(props, dict) else ""
                        if title:
                            self.extra_tabs[title] = []
                    elif isinstance(req, dict) and "deleteSheet" in req:
                        del_s = req["deleteSheet"]
                        sid = del_s.get("sheetId") if isinstance(del_s, dict) else -1
                        for idx, name in enumerate(list(self.extra_tabs), start=2):
                            if 300 + idx == sid:
                                self.extra_tabs.pop(name, None)
            return HttpResponse(status_code=200, text="", json_data={"replies": [{}]})
        if ":append" in decoded and isinstance(json_body, dict):
            vals = json_body.get("values")
            if isinstance(vals, list):
                for name in self.extra_tabs:
                    if f"'{name}'!" in decoded:
                        for row in vals:
                            if isinstance(row, list):
                                self.extra_tabs[name].append(list(row))
                        r_num = len(self.extra_tabs[name])
                        return HttpResponse(
                            status_code=200,
                            text="",
                            json_data={"updates": {"updatedRange": f"'{name}'!A{r_num}:G{r_num}"}},
                        )
        if ":clear" in decoded:
            return HttpResponse(status_code=200, text="", json_data={"clearedRange": decoded})
        return HttpResponse(status_code=200, text="", json_data={})


@pytest.mark.asyncio
async def test_finance_sheet_mutation_tools_and_mirror_log() -> None:
    loaded = load_extension_from_dir(REPO_ROOT / "extensions" / "finance")
    tools = {t.schema.name: t.handler for t in loaded.tools}
    http = _FakeSheetOpsHttp()
    ctx = _StubContext(http=http)
    sheet_url = "https://docs.google.com/spreadsheets/d/ops-sheet/edit"

    # 1. Create a new tab with headers
    created = await tools["ext_finance_create_tab"](
        ctx,
        tab_name="Lançamentos",
        headers="Data,Descrição,Valor,Categoria,Tipo,Mês Ref,Notas",
        spreadsheet_url=sheet_url,
    )
    assert isinstance(created, dict)
    assert created["created"] is True
    assert created["tab_name"] == "Lançamentos"
    assert created["header_range"] == "A1:G1"
    assert http.extra_tabs["Lançamentos"][0] == [
        "Data",
        "Descrição",
        "Valor",
        "Categoria",
        "Tipo",
        "Mês Ref",
        "Notas",
    ]

    # Duplicate tab is rejected cleanly
    dup = await tools["ext_finance_create_tab"](
        ctx, tab_name="Lançamentos", spreadsheet_url=sheet_url
    )
    assert isinstance(dup, dict) and "error" in dup

    # 2. read_cells reads arbitrary range
    read_res = await tools["ext_finance_read_cells"](
        ctx, tab_name="Lançamentos", cell_range="A1:G5", spreadsheet_url=sheet_url
    )
    assert isinstance(read_res, dict) and read_res["row_count"] == 1

    # 3. write_cells: append succeeds, overwrite on non-empty requires confirmation
    appended = await tools["ext_finance_write_cells"](
        ctx,
        tab_name="Lançamentos",
        cell_range="A1:G",
        rows_json='[["16/12/2026", "Uber", 15.9, "Transporte", "Débito", "Dezembro", ""]]',
        mode="append",
        spreadsheet_url=sheet_url,
    )
    assert isinstance(appended, dict) and appended["written"] is True

    blocked_ow = await tools["ext_finance_write_cells"](
        ctx,
        tab_name="Lançamentos",
        cell_range="A1:A1",
        rows_json='[["NewHeader"]]',
        mode="overwrite",
        confirmed=False,
        spreadsheet_url=sheet_url,
    )
    assert isinstance(blocked_ow, dict) and blocked_ow["needs_confirmation"] is True

    empty_ow = await tools["ext_finance_write_cells"](
        ctx,
        tab_name="Lançamentos",
        cell_range="Z1:Z1",
        rows_json='[["Note"]]',
        mode="overwrite",
        confirmed=False,
        spreadsheet_url=sheet_url,
    )
    assert isinstance(empty_ow, dict) and empty_ow["written"] is True

    confirmed_ow = await tools["ext_finance_write_cells"](
        ctx,
        tab_name="Lançamentos",
        cell_range="A1:A1",
        rows_json='[["Data"]]',
        mode="overwrite",
        confirmed=True,
        spreadsheet_url=sheet_url,
    )
    assert isinstance(confirmed_ow, dict) and confirmed_ow["written"] is True

    # 4. Save blueprint with mirror_log_tab and verify dual-write + dated Transactions/Pace
    # Restore full header + 1 dated row after overwrite test
    http.extra_tabs["Lançamentos"] = [
        ["Data", "Descrição", "Valor", "Categoria", "Tipo", "Mês Ref", "Notas"],
        ["16/12/2026", "Uber", "R$ 15,90", "Transporte", "Débito", "Dezembro", ""],
    ]
    saved = await tools["ext_finance_save_sheet_map"](
        ctx,
        spreadsheet_url=sheet_url,
        expense_source="Débito",
        future_source="Crédito",
        income_source="Renda",
        investment_source="Investimentos",
        balance_source="Balanço Mensal",
        balance_income_label="Renda",
        balance_investment_label="Investimentos",
        balance_free_label="Livre",
        note_column_header="Descrição",
        columns=(
            "date=Data,desc=Descrição|Nome,amount=Valor,category=Categoria,"
            "type=Tipo,expense_val=Débito,future_val=Crédito"
        ),
        mirror_log_tab="Lançamentos",
        tab_mode="monthly_tabs",
    )
    assert isinstance(saved, dict) and saved["saved"] is True

    # Transactions uses dated Lançamentos without double-counting Spending Breakdown
    recent = await loaded.widget_handlers["finance.recent"](ctx, {"filter": "All"}, ctx.now())
    assert isinstance(recent, ListWidget)
    assert len(recent.items) == 1
    assert recent.items[0].title == "Uber"
    assert (recent.items[0].subtitle or "").startswith("Dec 16")

    pace = await loaded.widget_handlers["finance.cashflow"](ctx, {"view": "Pace"}, ctx.now())
    assert isinstance(pace, ChartWidget)
    assert len(pace.series) == 2

    # add_entry dual-writes to Dezembro matrix AND Lançamentos tab
    dual = await tools["ext_finance_add_entry"](
        ctx,
        description="Cinema",
        amount=45.0,
        tx_type="future",
        category="Lazer",
        account="Crédito",
        date="16/12/2026",
    )
    assert isinstance(dual, dict)
    assert dual["saved"] is True
    assert dual["mirror_log_tab"] == "Lançamentos"
    assert len(http.extra_tabs["Lançamentos"]) == 3
    assert http.extra_tabs["Lançamentos"][-1][:5] == [
        "16/12/2026",
        "Cinema",
        45.0,
        "Lazer",
        "Crédito",
    ]

    # 5. clear_or_delete requires confirmation before clearing or deleting
    blocked_clear = await tools["ext_finance_clear_or_delete"](
        ctx,
        tab_name="Lançamentos",
        cell_range="A2:G3",
        confirmed=False,
        spreadsheet_url=sheet_url,
    )
    assert isinstance(blocked_clear, dict) and blocked_clear["needs_confirmation"] is True

    cleared = await tools["ext_finance_clear_or_delete"](
        ctx,
        tab_name="Lançamentos",
        cell_range="A2:G3",
        confirmed=True,
        spreadsheet_url=sheet_url,
    )
    assert isinstance(cleared, dict) and cleared["cleared"] is True

    blocked_del = await tools["ext_finance_clear_or_delete"](
        ctx,
        tab_name="Lançamentos",
        delete_tab=True,
        confirmed=False,
        spreadsheet_url=sheet_url,
    )
    assert isinstance(blocked_del, dict) and blocked_del["needs_confirmation"] is True

    deleted = await tools["ext_finance_clear_or_delete"](
        ctx,
        tab_name="Lançamentos",
        delete_tab=True,
        confirmed=True,
        spreadsheet_url=sheet_url,
    )
    assert isinstance(deleted, dict) and deleted["deleted"] is True
    assert "Lançamentos" not in http.extra_tabs
