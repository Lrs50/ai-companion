import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS_ROOT = REPO_ROOT / "extensions"

FORBIDDEN_IMPORT_PREFIXES = (
    "ai_companion.services",
    "ai_companion.adapters",
    "ai_companion.entrypoints",
    "alembic",
    "aiosqlite",
    "fastapi",
    "pwdlib",
    "pydantic_settings",
    "sqlalchemy",
    "uvicorn",
)


def find_forbidden_extension_imports(extensions_dir: Path) -> list[str]:
    violations: list[str] = []
    if not extensions_dir.exists():
        return violations

    for ext_dir in sorted(p for p in extensions_dir.iterdir() if p.is_dir()):
        ext_name = ext_dir.name
        for py_file in sorted(ext_dir.rglob("*.py")):
            if "tests" in py_file.relative_to(ext_dir).parts:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                imported: list[str] = []
                if isinstance(node, ast.Import):
                    imported = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module is not None:
                    imported = [node.module]

                for mod in imported:
                    if mod.startswith(FORBIDDEN_IMPORT_PREFIXES):
                        violations.append(f"{py_file}: forbidden import '{mod}'")
                    elif mod.startswith("extensions.") and not mod.startswith(
                        f"extensions.{ext_name}."
                    ):
                        violations.append(f"{py_file}: cross-extension import '{mod}'")
    return violations


def test_repo_extensions_respect_sdk_boundary() -> None:
    assert find_forbidden_extension_imports(EXTENSIONS_ROOT) == []


def test_extension_boundary_guard_catches_violations(tmp_path: Path) -> None:
    ext = tmp_path / "sample"
    ext.mkdir()
    (ext / "ok.py").write_text("from ai_companion.domain.health import HealthStatus\n")
    assert find_forbidden_extension_imports(tmp_path) == []

    (ext / "bad.py").write_text(
        "from ai_companion.adapters.settings import Settings\nimport extensions.other.mod\n"
    )
    violations = find_forbidden_extension_imports(tmp_path)
    assert len(violations) == 2
    assert any("ai_companion.adapters.settings" in v for v in violations)
    assert any("extensions.other.mod" in v for v in violations)
