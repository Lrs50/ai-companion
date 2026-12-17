import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from types import UnionType
from typing import Literal, Protocol, Union, get_args, get_origin, get_type_hints, overload

from pydantic import BaseModel, Field

from ai_companion.domain.agent import ToolSchema

Tone = Literal["primary", "positive", "warm", "lavender"]
BadgeTone = Literal["neutral", "positive", "warm", "danger"]
DeltaTone = Literal["neutral", "positive", "negative", "warm"]


class KpiWidget(BaseModel):
    renderer: Literal["kpi"] = "kpi"
    value: str
    label: str
    unit: str | None = None
    delta: str | None = None
    delta_tone: DeltaTone = "neutral"
    sparkline: list[float] = Field(default_factory=list)
    empty_message: str | None = None


class ChartSeries(BaseModel):
    name: str
    values: list[float]
    tone: Tone = "primary"


class ChartWidget(BaseModel):
    renderer: Literal["chart"] = "chart"
    chart_type: Literal["bar", "line"] = "bar"
    labels: list[str] = Field(default_factory=list)
    series: list[ChartSeries] = Field(default_factory=list)
    summary: str | None = None
    value_prefix: str | None = None
    empty_message: str | None = None


class BreakdownItem(BaseModel):
    label: str
    value: float
    max_value: float | None = None
    display_value: str | None = None
    tone: Tone = "primary"


class BreakdownWidget(BaseModel):
    renderer: Literal["breakdown"] = "breakdown"
    items: list[BreakdownItem] = Field(default_factory=list)
    empty_message: str | None = None


class ListItem(BaseModel):
    id: str
    title: str
    subtitle: str | None = None
    badge: str | None = None
    badge_tone: BadgeTone = "neutral"
    meta: str | None = None
    href: str | None = None


class ListWidget(BaseModel):
    renderer: Literal["list"] = "list"
    items: list[ListItem] = Field(default_factory=list)
    empty_message: str | None = None


WidgetPayload = KpiWidget | ChartWidget | BreakdownWidget | ListWidget | dict[str, object]


class RecordInput(BaseModel):
    record_type: str = Field(min_length=1, max_length=64)
    external_id: str = Field(min_length=1, max_length=160)
    occurred_at: datetime
    payload: dict[str, object] = Field(default_factory=dict)


class ExtensionRecord(BaseModel):
    id: str
    user_id: str
    extension_id: str
    record_type: str
    external_id: str
    occurred_at: datetime
    payload: dict[str, object] = Field(default_factory=dict)
    synced_at: datetime


class WorldStateSlice(BaseModel):
    summary: str = Field(max_length=1200)
    metrics: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class ExtensionEvent(BaseModel):
    extension_id: str = Field(min_length=1, max_length=64)
    event_type: str = Field(min_length=1, max_length=64)
    payload: dict[str, object] = Field(default_factory=dict)
    occurred_at: datetime


@dataclass(frozen=True)
class HttpResponse:
    status_code: int
    text: str
    headers: dict[str, str] = field(default_factory=dict)
    json_data: object | None = None

    def json(self) -> object:
        return self.json_data


def format_http_error(prefix: str, response: HttpResponse) -> str:
    detail = ""
    body = response.json()
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict) and isinstance(err.get("message"), str):
            detail = err["message"].strip()
        elif isinstance(err, str):
            detail = err.strip()
        elif isinstance(body.get("error_description"), str):
            detail = str(body["error_description"]).strip()
        elif isinstance(body.get("message"), str):
            detail = str(body["message"]).strip()
    if not detail and response.text.strip():
        detail = " ".join(response.text.strip().split())
    if not detail:
        return f"{prefix} (HTTP {response.status_code})."
    return f"{prefix} (HTTP {response.status_code}): {detail}"


class ExtensionHttpClient(Protocol):
    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> HttpResponse: ...

    async def post(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse: ...

    async def put(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse: ...

    async def patch(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> HttpResponse: ...

    async def delete(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse: ...


class ExtensionRecordStore(Protocol):
    async def upsert(self, record: RecordInput) -> ExtensionRecord: ...
    async def upsert_many(self, records: list[RecordInput]) -> int: ...
    async def replace_type(self, record_type: str, records: list[RecordInput]) -> int: ...
    async def delete(self, external_id: str) -> bool: ...
    async def query(
        self,
        *,
        record_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 50,
        order: Literal["asc", "desc"] = "asc",
    ) -> list[ExtensionRecord]: ...


class ExtensionSecretStore(Protocol):
    async def get(self, key: str) -> str | None: ...


class ExtensionOAuthClient(Protocol):
    async def access_token(self) -> str | None: ...
    async def is_connected(self) -> bool: ...


class ExtensionCompanionBridge(Protocol):
    async def set_state(self, state_id: str, *, perch: str | None = None) -> None: ...


class ExtensionEventEmitter(Protocol):
    async def emit(
        self,
        event_type: str,
        payload: dict[str, object] | None = None,
    ) -> None: ...


class ExtensionContext(Protocol):
    @property
    def user_id(self) -> str: ...
    @property
    def extension_id(self) -> str: ...
    @property
    def config(self) -> dict[str, object]: ...
    @property
    def http(self) -> ExtensionHttpClient: ...
    @property
    def records(self) -> ExtensionRecordStore: ...
    @property
    def secrets(self) -> ExtensionSecretStore: ...
    @property
    def oauth(self) -> ExtensionOAuthClient: ...
    @property
    def companion(self) -> ExtensionCompanionBridge: ...
    @property
    def events(self) -> ExtensionEventEmitter: ...
    def now(self) -> datetime: ...


SyncHandler = Callable[[ExtensionContext, datetime], Awaitable[None]]
SummarizeHandler = Callable[[ExtensionContext, datetime], Awaitable[WorldStateSlice]]
WidgetHandler = Callable[
    [ExtensionContext, dict[str, object], datetime],
    Awaitable[WidgetPayload],
]
WidgetActionHandler = Callable[
    [ExtensionContext, dict[str, object], datetime],
    Awaitable[dict[str, object]],
]
AgentToolHandler = Callable[..., Awaitable[object]]

SDK_HOOK_ATTR = "__ai_companion_hook__"


@dataclass(frozen=True)
class HookMetadata:
    kind: Literal["sync", "summarize", "widget", "widget_action", "agent_tool"]
    name: str | None = None
    label: str | None = None
    description: str | None = None


def sync[F: Callable[..., object]](fn: F) -> F:
    setattr(fn, SDK_HOOK_ATTR, HookMetadata(kind="sync"))
    return fn


def summarize[F: Callable[..., object]](fn: F) -> F:
    setattr(fn, SDK_HOOK_ATTR, HookMetadata(kind="summarize"))
    return fn


class _HookDecorator(Protocol):
    def __call__[F: Callable[..., object]](self, fn: F) -> F: ...


def widget(widget_id: str) -> _HookDecorator:
    def decorator[F: Callable[..., object]](fn: F) -> F:
        setattr(fn, SDK_HOOK_ATTR, HookMetadata(kind="widget", name=widget_id))
        return fn

    return decorator


def widget_action(action_name: str) -> _HookDecorator:
    def decorator[F: Callable[..., object]](fn: F) -> F:
        setattr(fn, SDK_HOOK_ATTR, HookMetadata(kind="widget_action", name=action_name))
        return fn

    return decorator


@overload
def agent_tool[F: Callable[..., object]](fn: F) -> F: ...


@overload
def agent_tool[F: Callable[..., object]](
    fn: None = None,
    *,
    name: str | None = None,
    label: str | None = None,
    description: str | None = None,
) -> Callable[[F], F]: ...


def agent_tool[F: Callable[..., object]](
    fn: F | None = None,
    *,
    name: str | None = None,
    label: str | None = None,
    description: str | None = None,
) -> F | Callable[[F], F]:
    def decorator(target: F) -> F:
        setattr(
            target,
            SDK_HOOK_ATTR,
            HookMetadata(
                kind="agent_tool",
                name=name or target.__name__,
                label=label,
                description=description,
            ),
        )
        return target

    if fn is not None:
        return decorator(fn)
    return decorator


def get_hook_metadata(obj: object) -> HookMetadata | None:
    meta = getattr(obj, SDK_HOOK_ATTR, None)
    return meta if isinstance(meta, HookMetadata) else None


def _python_type_to_json_schema(annotation: object) -> dict[str, object]:
    origin = get_origin(annotation)
    args = get_args(annotation)

    if origin in (Union, UnionType):
        non_none = [arg for arg in args if arg is not type(None)]
        if len(non_none) == 1:
            return _python_type_to_json_schema(non_none[0])
        return {"type": "string"}

    if origin is Literal:
        values = [value for value in args if isinstance(value, (str, int, float, bool))]
        base_type = "string"
        if values and all(isinstance(v, bool) for v in values):
            base_type = "boolean"
        elif values and all(isinstance(v, int) for v in values):
            base_type = "integer"
        return {"type": base_type, "enum": values}

    if origin is list:
        item_schema = _python_type_to_json_schema(args[0]) if args else {"type": "string"}
        return {"type": "array", "items": item_schema}

    if annotation is bool:
        return {"type": "boolean"}
    if annotation is int:
        return {"type": "integer"}
    if annotation is float:
        return {"type": "number"}
    if annotation is str:
        return {"type": "string"}
    return {"type": "string"}


def infer_tool_schema(
    fn: AgentToolHandler,
    *,
    extension_id: str,
    name: str | None = None,
    label: str | None = None,
    description: str | None = None,
) -> ToolSchema:
    raw_name = name or fn.__name__
    prefixed_name = (
        raw_name
        if raw_name.startswith(f"ext_{extension_id}_")
        else f"ext_{extension_id}_{raw_name}"
    )
    resolved_label = label or raw_name.replace("_", " ").title()
    doc = inspect.getdoc(fn) or ""
    resolved_description = description or (doc.splitlines()[0] if doc else resolved_label)

    try:
        hints = get_type_hints(fn)
    except Exception:
        hints = {}

    sig = inspect.signature(fn)
    properties: dict[str, dict[str, object]] = {}
    required: list[str] = []

    for index, (param_name, param) in enumerate(sig.parameters.items()):
        if index == 0 and param_name == "ctx":
            continue
        annotation = hints.get(param_name, str)
        prop_schema = _python_type_to_json_schema(annotation)
        if param.default is inspect.Parameter.empty:
            required.append(param_name)
        else:
            if isinstance(param.default, (str, int, float, bool)) or param.default is None:
                prop_schema["default"] = param.default
        properties[param_name] = prop_schema

    return ToolSchema(
        name=prefixed_name,
        label=resolved_label,
        description=resolved_description,
        parameters={
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    )
