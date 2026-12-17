import importlib.util
import json
import sys
import types
from pathlib import Path
from typing import cast

from ai_companion.domain.extensions import (
    ExtensionManifest,
    LoadedExtension,
    RegisteredExtensionTool,
    WidgetDeclaration,
)
from ai_companion.domain.sdk import (
    AgentToolHandler,
    SummarizeHandler,
    SyncHandler,
    WidgetActionHandler,
    WidgetHandler,
    get_hook_metadata,
    infer_tool_schema,
)


def load_extension_from_dir(extension_dir: Path) -> LoadedExtension:
    manifest_path = extension_dir / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError(f"Extension directory '{extension_dir}' is missing manifest.json.")

    raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = ExtensionManifest.model_validate(raw_manifest)
    if manifest.id != extension_dir.name:
        raise ValueError(
            f"Extension directory name '{extension_dir.name}' must match manifest id "
            f"'{manifest.id}'."
        )

    module_path = extension_dir / "extension.py"
    if not module_path.is_file():
        raise ValueError(f"Extension '{manifest.id}' is missing extension.py.")

    pkg_name = f"ai_companion_ext_{manifest.id.replace('-', '_')}"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(extension_dir)]
    pkg.__package__ = pkg_name
    sys.modules[pkg_name] = pkg

    module_name = f"{pkg_name}.extension"
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise ValueError(f"Could not create module spec for extension '{manifest.id}'.")

    module = importlib.util.module_from_spec(spec)
    module.__package__ = pkg_name
    sys.modules[module_name] = module
    spec.loader.exec_module(module)

    sync_handler: SyncHandler | None = None
    summarize_handler: SummarizeHandler | None = None
    widget_handlers: dict[str, WidgetHandler] = {}
    action_handlers: dict[str, WidgetActionHandler] = {}
    tools: list[RegisteredExtensionTool] = []

    for attr_name in dir(module):
        obj = getattr(module, attr_name)
        meta = get_hook_metadata(obj)
        if meta is None or not callable(obj):
            continue

        if meta.kind == "sync":
            if sync_handler is not None:
                raise ValueError(f"Extension '{manifest.id}' defines more than one @sync handler.")
            sync_handler = cast(SyncHandler, obj)
        elif meta.kind == "summarize":
            if summarize_handler is not None:
                raise ValueError(
                    f"Extension '{manifest.id}' defines more than one @summarize handler."
                )
            summarize_handler = cast(SummarizeHandler, obj)
        elif meta.kind == "widget" and meta.name:
            widget_handlers[meta.name] = cast(WidgetHandler, obj)
        elif meta.kind == "widget_action" and meta.name:
            action_handlers[meta.name] = cast(WidgetActionHandler, obj)
        elif meta.kind == "agent_tool":
            tool_handler = cast(AgentToolHandler, obj)
            schema = infer_tool_schema(
                tool_handler,
                extension_id=manifest.id,
                name=meta.name,
                label=meta.label,
                description=meta.description,
            )
            tools.append(
                RegisteredExtensionTool(
                    extension_id=manifest.id,
                    schema=schema,
                    handler=tool_handler,
                )
            )

    if manifest.pixel_icon and not (extension_dir / manifest.pixel_icon).is_file():
        raise ValueError(
            f"Extension '{manifest.id}' is missing declared pixel_icon '{manifest.pixel_icon}'."
        )

    declared_widget_ids = {widget_decl.id for widget_decl in manifest.widgets}
    missing_handlers = declared_widget_ids - set(widget_handlers.keys())
    if missing_handlers:
        missing_str = ", ".join(sorted(missing_handlers))
        raise ValueError(
            f"Extension '{manifest.id}' is missing @widget handler(s) for: {missing_str}"
        )

    if sync_handler is None:
        raise ValueError(f"Extension '{manifest.id}' must define a @sync handler.")
    if summarize_handler is None:
        raise ValueError(f"Extension '{manifest.id}' must define a @summarize handler.")

    return LoadedExtension(
        manifest=manifest,
        root_dir=extension_dir,
        sync_handler=sync_handler,
        summarize_handler=summarize_handler,
        widget_handlers=widget_handlers,
        action_handlers=action_handlers,
        tools=tools,
    )


class FileExtensionRegistry:
    def __init__(self, root_dir: Path) -> None:
        self._root_dir = root_dir
        self._extensions: dict[str, LoadedExtension] = {}
        self.reload()

    def reload(self) -> None:
        loaded: dict[str, LoadedExtension] = {}
        if self._root_dir.is_dir():
            for child in sorted(self._root_dir.iterdir()):
                if not child.is_dir() or child.name.startswith((".", "_")):
                    continue
                if not (child / "manifest.json").is_file():
                    continue
                ext = load_extension_from_dir(child)
                loaded[ext.manifest.id] = ext
        self._extensions = loaded

    def list_extensions(self) -> list[LoadedExtension]:
        return list(self._extensions.values())

    def get(self, extension_id: str) -> LoadedExtension | None:
        return self._extensions.get(extension_id)

    def find_widget_owner(
        self,
        widget_id: str,
    ) -> tuple[LoadedExtension, WidgetDeclaration] | None:
        for ext in self._extensions.values():
            for widget_decl in ext.manifest.widgets:
                if widget_decl.id == widget_id:
                    return (ext, widget_decl)
        return None
