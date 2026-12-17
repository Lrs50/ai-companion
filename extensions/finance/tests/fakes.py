from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import unquote

from ai_companion.domain.sdk import (
    ExtensionHttpClient,
    ExtensionRecord,
    HttpResponse,
    RecordInput,
)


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
class _StubEvents:
    emitted: list[tuple[str, dict[str, object]]] = field(default_factory=list)

    async def emit(
        self,
        event_type: str,
        payload: dict[str, object] | None = None,
    ) -> None:
        self.emitted.append((event_type, dict(payload) if payload is not None else {}))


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

    async def replace_type(self, record_type: str, records: list[RecordInput]) -> int:
        keep_ids = {item.external_id for item in records}
        for ext_id in list(self.rows.keys()):
            if self.rows[ext_id].record_type == record_type and ext_id not in keep_ids:
                del self.rows[ext_id]
        return await self.upsert_many(records)

    async def delete(self, external_id: str) -> bool:
        return self.rows.pop(external_id, None) is not None

    async def query(
        self,
        *,
        record_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 50,
        order: Literal["asc", "desc"] = "asc",
    ) -> list[ExtensionRecord]:
        matched = [
            rec
            for rec in self.rows.values()
            if (record_type is None or rec.record_type == record_type)
            and (since is None or rec.occurred_at >= since)
            and (until is None or rec.occurred_at <= until)
        ]
        matched.sort(key=lambda r: r.occurred_at, reverse=(order == "desc"))
        return matched[:limit]


@dataclass
class _StubContext:
    http: ExtensionHttpClient
    records: _StubRecords = field(default_factory=_StubRecords)
    secrets: _StubSecrets = field(default_factory=_StubSecrets)
    oauth: _StubOAuth = field(default_factory=_StubOAuth)
    companion: _StubCompanion = field(default_factory=_StubCompanion)
    events: _StubEvents = field(default_factory=_StubEvents)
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
