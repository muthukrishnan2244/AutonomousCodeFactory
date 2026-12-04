"""Stage 1: map click's public API from its AST and list the existing test IDs."""

from __future__ import annotations

import ast
from pathlib import Path

from ..config import CLICK_COMMIT, Settings
from ..pytest_run import pytest
from ..repo import ensure_check_venv, ensure_click
from ..util import log, read_json, write_json


def _params(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    a = fn.args
    names = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]
    if a.vararg:
        names.append("*" + a.vararg.arg)
    if a.kwarg:
        names.append("**" + a.kwarg.arg)
    return names


def map_module(path: Path) -> dict:
    tree = ast.parse(path.read_text())
    mod = {"classes": {}, "functions": {}, "names": []}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            methods = {
                m.name: _params(m)
                for m in node.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            bases = [ast.unparse(b) for b in node.bases]
            mod["classes"][node.name] = {"bases": bases, "methods": methods}
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            mod["functions"][node.name] = _params(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            mod["names"] += [t.id for t in targets if isinstance(t, ast.Name)]
    return mod


def map_source(src_root: Path) -> dict:
    return {
        p.stem: map_module(p)
        for p in sorted((src_root / "src" / "click").glob("*.py"))
    }


def summary_text(api: dict, modules=("core", "types", "decorators", "formatting", "exceptions")) -> str:
    """A compact signature listing used in prompts."""
    lines = []
    for mod in modules:
        m = api.get(mod, {})
        lines.append(f"# click/{mod}.py")
        for cls, info in m.get("classes", {}).items():
            if cls.startswith("_"):
                continue
            lines.append(f"class {cls}({', '.join(info['bases'])})")
            for meth, params in info["methods"].items():
                if meth.startswith("_") and meth != "__init__":
                    continue
                lines.append(f"    def {meth}({', '.join(params)})")
        for fn, params in m.get("functions", {}).items():
            if not fn.startswith("_"):
                lines.append(f"def {fn}({', '.join(params)})")
    return "\n".join(lines)


def collect_test_ids(settings: Settings, repo: Path) -> list[str]:
    py = ensure_check_venv(settings)
    run = pytest(py, repo, ["tests"])
    return sorted(i for i, o in run.outcomes.items() if o == "passed")


def analyze(settings: Settings) -> dict:
    out = settings.work / "analysis.json"
    if out.exists():
        data = read_json(out)
        if data.get("commit") == CLICK_COMMIT:
            return data
    src = ensure_click(settings)
    log("1 analyzer", "mapping the AST of src/click")
    api = map_source(src)
    log("1 analyzer", "running the existing test suite at the pinned commit")
    tests = collect_test_ids(settings, src)
    data = {"commit": CLICK_COMMIT, "api": api, "passing_tests": tests}
    write_json(out, data)
    log("1 analyzer", f"{sum(len(m['classes']) for m in api.values())} classes, {len(tests)} passing tests")
    return data
