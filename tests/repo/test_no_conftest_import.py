"""No test imports from `conftest`.

Every directory's conftest has the same module name, so `from conftest import x`
takes whichever one pytest loaded last: two directories that pass alone fail to
import when they run together. Shared code goes in a `helpers_*.py` module.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _imports_conftest(path: Path) -> bool:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names: list[str] = []
        if isinstance(node, ast.ImportFrom):
            names = [node.module or "", *(alias.name for alias in node.names)]
        elif isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        if any(name.split(".")[-1] == "conftest" for name in names):
            return True
    return False


def test_no_test_imports_from_conftest() -> None:
    files = [
        path
        for folder in ("packages", "tests")
        for path in (ROOT / folder).rglob("*.py")
        if "tests" in path.relative_to(ROOT).parts and ".venv" not in path.parts
    ]
    assert files
    assert [str(p.relative_to(ROOT)) for p in sorted(files) if _imports_conftest(p)] == []
