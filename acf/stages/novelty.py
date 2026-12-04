"""Stage 3: drop ideas that already exist upstream or repeat another idea."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from ..config import Settings
from ..util import log, run
from .analyzer import map_module

STOP = set("a an the and or of to in on for with is are be by as it its into from that this when "
           "which can any each new click option options command commands".split())


def _tokens(idea: dict) -> set[str]:
    text = f"{idea.get('title', '')} {idea.get('summary', '')}".lower()
    return {w for w in re.findall(r"[a-z_]{3,}", text) if w not in STOP}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def map_ref(repo: Path, ref: str) -> dict:
    """AST map of src/click at a git ref (e.g. upstream main)."""
    files = run(["git", "ls-tree", "--name-only", ref, "src/click/"], cwd=repo, check=False).stdout.split()
    api = {}
    for f in files:
        if not f.endswith(".py"):
            continue
        text = run(["git", "show", f"{ref}:{f}"], cwd=repo).stdout
        tmp = repo.parent / ".novelty_tmp.py"
        tmp.write_text(text)
        try:
            api[Path(f).stem] = map_module(tmp)
        except SyntaxError:
            pass
        finally:
            tmp.unlink(missing_ok=True)
    return api


def _class_chain(api: dict, module: str, cls: str) -> list[dict]:
    """The class and its click base classes (resolved by name across modules)."""
    by_name = {}
    for m in api.values():
        by_name.update(m.get("classes", {}))
    chain, todo, seen = [], [cls], set()
    while todo:
        name = todo.pop()
        if name in seen or name not in by_name:
            continue
        seen.add(name)
        info = by_name[name]
        chain.append(info)
        todo += [b.split(".")[-1].split("[")[0] for b in info["bases"]]
    return chain


def exists_in(api: dict, item: dict) -> bool:
    name, kind, module = item.get("name"), item.get("kind"), item.get("module") or ""
    if not name:
        return False
    if kind in ("class", "function"):
        return any(
            name in m.get("classes", {}) or name in m.get("functions", {}) or name in m.get("names", [])
            for m in api.values()
        )
    if kind == "param":
        target = (item.get("target") or "").replace("click.", "")
        parts = [p for p in target.split(".") if p and p not in api]
        if not parts:
            return False
        if parts[0][:1].isupper():
            method = parts[1] if len(parts) > 1 else None
            for info in _class_chain(api, module, parts[0]):
                for meth, ps in info["methods"].items():
                    if (method is None or meth == method) and name in ps:
                        return True
            return False
        return any(name in m.get("functions", {}).get(parts[0], []) for m in api.values())
    return False


def _api_key(item: dict) -> tuple:
    """A new name is the same API only if it is added to the same place."""
    target = (item.get("target") or "").replace("click.", "").split(".")[-2:] if item.get("kind") == "param" else []
    return (item.get("kind"), ".".join(target), item.get("name"))


def gate(settings: Settings, analysis: dict, ideas: list[dict]) -> tuple[list[dict], list[dict]]:
    repo = settings.click_src
    run(["git", "fetch", "--quiet", "origin", "main"], cwd=repo, check=False, timeout=300)
    upstream = {"pinned": analysis["api"]}
    has_main = run(["git", "rev-parse", "--verify", "--quiet", "FETCH_HEAD"], cwd=repo, check=False)
    if has_main.returncode == 0:
        upstream["main"] = map_ref(repo, "FETCH_HEAD")
    changes = (repo / "CHANGES.md").read_text().lower() if (repo / "CHANGES.md").exists() else ""

    kept, dropped = [], []
    for idea in ideas:
        reason = None
        for where, api in upstream.items():
            hit = next((i for i in idea["new_api"] if exists_in(api, i)), None)
            if hit:
                reason = f"`{hit['name']}` already exists in click ({where})"
                break
        if not reason:
            for i in idea["new_api"]:
                if len(i.get("name", "")) > 6 and f"``{i['name'].lower()}``" in changes:
                    reason = f"`{i['name']}` is mentioned in CHANGES.md"
                    break
        if not reason:
            mine = _tokens(idea)
            names = {_api_key(i) for i in idea["new_api"]}
            for other in kept:
                if jaccard(mine, _tokens(other)) >= 0.5:
                    reason = f"near-duplicate of {other['slug']}"
                elif names & {_api_key(i) for i in other["new_api"]}:
                    reason = f"adds the same API as {other['slug']}"
                if reason:
                    break
        if reason:
            idea["dropped"] = reason
            dropped.append(idea)
            log("3 novelty", f"DROP {idea['slug']}: {reason}")
        else:
            kept.append(idea)
            log("3 novelty", f"keep {idea['slug']}")
    return kept, dropped
