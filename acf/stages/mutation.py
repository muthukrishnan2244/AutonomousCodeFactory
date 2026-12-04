"""Stage 8: break the reference solution on purpose; the hidden tests must notice.

Mutants are made only on lines the solution patch adds, by small AST-guided
source edits (flip a comparison, swap and/or, drop a raise, return None, ...).
A mutant is killed when at least one hidden test fails or times out on it.
"""

from __future__ import annotations

import ast
import difflib
import random
import re
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings
from ..pytest_run import pytest
from ..repo import apply_patch, reset

CMP_SWAP = {
    ast.Eq: "!=", ast.NotEq: "==", ast.Lt: ">=", ast.GtE: "<", ast.Gt: "<=", ast.LtE: ">",
    ast.In: "not in", ast.NotIn: "in", ast.Is: "is not", ast.IsNot: "is",
}
BIN_SWAP = {ast.Add: "-", ast.Sub: "+", ast.Mult: "/", ast.Div: "*", ast.FloorDiv: "*", ast.Mod: "*"}


@dataclass
class Mutant:
    file: str
    line: int
    op: str
    source: str  # the whole mutated file
    diff: str


def added_lines(patch: str) -> dict[str, set[int]]:
    """{file: line numbers (in the patched file) that the patch adds}."""
    result: dict[str, set[int]] = {}
    current, line = None, 0
    for raw in patch.splitlines():
        if raw.startswith("+++ "):
            path = raw[4:].strip()
            current = path[2:] if path.startswith("b/") else None
            if current and not current.endswith(".py"):
                current = None
            continue
        m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
        if m:
            line = int(m.group(1))
            continue
        if current is None or raw.startswith("--- "):
            continue
        if raw.startswith("+"):
            result.setdefault(current, set()).add(line)
            line += 1
        elif raw.startswith("-"):
            pass
        else:
            line += 1
    return result


def _offsets(source: str) -> list[int]:
    starts, pos = [0], 0
    for ln in source.splitlines(keepends=True):
        pos += len(ln)
        starts.append(pos)
    return starts


def _annotation_ids(tree: ast.AST) -> set[int]:
    ids = set()
    for node in ast.walk(tree):
        anns = []
        if isinstance(node, ast.arg) and node.annotation:
            anns.append(node.annotation)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
            anns.append(node.returns)
        if isinstance(node, ast.AnnAssign):
            anns.append(node.annotation)
        for a in anns:
            ids.update(id(n) for n in ast.walk(a))
    return ids


def _docstring_ids(tree: ast.AST) -> set[int]:
    ids = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            ids.add(id(body[0].value))
            ids.add(id(body[0]))
    return ids


def _edits(node: ast.AST, seg: str) -> list[tuple[str, str]]:
    """(operator name, replacement source) pairs for one node."""
    out = []
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in CMP_SWAP:
        text = f"{ast.unparse(node.left)} {CMP_SWAP[type(node.ops[0])]} {ast.unparse(node.comparators[0])}"
        out.append(("compare", f"({text})"))
    elif isinstance(node, ast.BoolOp):
        op = " or " if isinstance(node.op, ast.And) else " and "
        out.append(("boolop", "(" + op.join(f"({ast.unparse(v)})" for v in node.values) + ")"))
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        out.append(("not", f"({ast.unparse(node.operand)})"))
    elif isinstance(node, ast.BinOp) and type(node.op) in BIN_SWAP:
        out.append(("binop", f"({ast.unparse(node.left)} {BIN_SWAP[type(node.op)]} {ast.unparse(node.right)})"))
    elif isinstance(node, ast.Constant):
        v = node.value
        if isinstance(v, bool):
            out.append(("const", repr(not v)))
        elif isinstance(v, int):
            out.append(("const", repr(v + 1)))
            if v != 0:
                out.append(("const", "0"))
        elif isinstance(v, float):
            out.append(("const", repr(v * 2 + 1)))
        elif isinstance(v, str) and v.strip():
            out.append(("string", repr("XX" + v[::-1][:12])))
    elif isinstance(node, ast.Return) and node.value is not None:
        out.append(("return", "return None"))
    elif isinstance(node, ast.Raise):
        out.append(("raise", "pass"))
    elif isinstance(node, ast.If):
        pass  # handled via test node below
    elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        out.append(("call", "pass"))
    elif isinstance(node, ast.Assign) and len(node.targets) == 1:
        out.append(("assign", "pass"))
    return out


def make_mutants(path: Path, rel: str, lines: set[int]) -> list[Mutant]:
    source = path.read_text()
    tree = ast.parse(source)
    skip = _annotation_ids(tree) | _docstring_ids(tree)
    offs = _offsets(source)
    targets = []
    for node in ast.walk(tree):
        if id(node) in skip or not hasattr(node, "lineno") or node.end_lineno is None:
            continue
        span = set(range(node.lineno, node.end_lineno + 1))
        if not span <= lines:
            continue
        targets.append(node)
        if isinstance(node, (ast.If, ast.While)) and node.test is not None:
            targets.append(("negate", node.test))

    mutants, seen = [], set()
    for t in targets:
        if isinstance(t, tuple):
            node = t[1]
            edits = [("negate-if", f"not ({ast.unparse(node)})")]
        else:
            node = t
            edits = None
        start = offs[node.lineno - 1] + node.col_offset
        end = offs[node.end_lineno - 1] + node.end_col_offset
        seg = source[start:end]
        for op, repl in (edits or _edits(node, seg)):
            new = source[:start] + repl + source[end:]
            if new == source or new in seen:
                continue
            try:
                ast.parse(new)
            except SyntaxError:
                continue
            seen.add(new)
            d = "".join(difflib.unified_diff(
                source.splitlines(keepends=True), new.splitlines(keepends=True),
                fromfile=f"a/{rel}", tofile=f"b/{rel}", n=1,
            ))
            mutants.append(Mutant(rel, node.lineno, op, new, d))
    return mutants


def run_gate(settings: Settings, repo: Path, patch: str, test_file: str, test_code: str,
             hidden_ids: list[str]) -> dict:
    reset(repo)
    apply_patch(repo, patch)
    (repo / test_file).write_text(test_code)
    mutants: list[Mutant] = []
    for rel, lines in added_lines(patch).items():
        if rel.startswith("src/") and (repo / rel).exists():
            mutants += make_mutants(repo / rel, rel, lines)
    total_made = len(mutants)
    if len(mutants) > settings.max_mutants:
        mutants = random.Random(0).sample(mutants, settings.max_mutants)
        mutants.sort(key=lambda m: (m.file, m.line, m.op))

    killed, survived = [], []
    for m in mutants:
        original = (repo / m.file).read_text()
        (repo / m.file).write_text(m.source)
        try:
            # a mutant can loop or allocate without end: cap time and memory
            run = pytest(settings.check_python, repo, [test_file], timeout=120, mem_limit_mb=1024)
        finally:
            (repo / m.file).write_text(original)
        dead = run.timed_out or bool(run.failed(hidden_ids))
        (killed if dead else survived).append(m)
    reset(repo)

    n = len(mutants)
    score = len(killed) / n if n else 0.0
    return {
        "mutants_made": total_made,
        "mutants_run": n,
        "killed": len(killed),
        "score": round(score, 3),
        "passed": n > 0 and score >= settings.mutation_threshold,
        "survivors": [{"file": m.file, "line": m.line, "op": m.op, "diff": m.diff} for m in survived],
    }
