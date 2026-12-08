"""AC-01: the functional core imports no harness/SDK/storage/transport/IO."""

import ast
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent / "src" / "asep" / "core"

FORBIDDEN = {
    "subprocess",
    "socket",
    "sqlite3",
    "asyncio",
    "httpx",
    "requests",
    "urllib",
    "mcp",
    "asep.adapters",
    "asep.application",
    "asep.cli",
    "asep.discovery",
    "asep.hooks",
    "asep.installer",
    "asep.mcp_server",
    "asep.parsers",
    "asep.storage",
    "opencode",
    "claude",
    "codex",
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
            found.add(node.module)
    return found


def test_core_files_exist() -> None:
    files = sorted(CORE_DIR.glob("*.py"))
    names = {p.name for p in files}
    assert {
        "information.py",
        "context.py",
        "lifecycle.py",
        "optimization.py",
        "evaluation.py",
    } <= names


def test_core_imports_no_forbidden_modules() -> None:
    offenders: dict[str, set[str]] = {}
    for path in sorted(CORE_DIR.glob("*.py")):
        bad = _imports(path) & FORBIDDEN
        if bad:
            offenders[path.name] = bad
    assert offenders == {}
