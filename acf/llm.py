"""LLM access through the Claude Code CLI, with a replay cache.

Every call is keyed by a hash of what was asked. Results are stored under
replay/<kind>/<hash>.json, which is committed, so `--replay` rebuilds every task
without network access or an API key.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import threading
from pathlib import Path
from typing import Callable

from .config import Settings
from .util import log, run


class ReplayMiss(RuntimeError):
    pass


# Parts of a prompt that change from run to run without changing what is asked: pytest's
# run time ("1 failed in 0.04s") and object addresses in tracebacks ("at 0x7f3a...").
_VOLATILE = [
    (re.compile(r"\b\d+(?:\.\d+)?s\b"), "<t>s"),
    (re.compile(r"0x[0-9a-fA-F]{6,}"), "0x<addr>"),
]


def _key(material) -> str:
    blob = json.dumps(material, sort_keys=True, ensure_ascii=False)
    for pattern, repl in _VOLATILE:
        blob = pattern.sub(repl, blob)
    return hashlib.sha256(blob.encode()).hexdigest()[:24]


def normalize(settings: Settings, material):
    """Replace the checkout's absolute path, so keys match in any clone."""
    blob = json.dumps(material, sort_keys=True, ensure_ascii=False)
    return json.loads(blob.replace(str(settings.root), "$ROOT"))


_LOCK = threading.Lock()
_COUNTS: dict[str, int] = {}
_INDEX: dict[str, dict[str, Path]] = {}


def label(scope: str, kind: str) -> str:
    """A stable name for the n-th call of `kind` for `scope` (e.g. a task) in this run."""
    with _LOCK:
        k = f"{scope}/{kind}"
        _COUNTS[k] = _COUNTS.get(k, 0) + 1
        return f"{k}/{_COUNTS[k]}"


def _by_label(settings: Settings, name: str) -> Path | None:
    with _LOCK:
        root = str(settings.replay)
        if root not in _INDEX:
            idx = {}
            for f in settings.replay.glob("*/*.json"):
                try:
                    lab = json.loads(f.read_text()).get("label")
                except (OSError, ValueError):
                    continue
                if lab:
                    idx[lab] = f
            _INDEX[root] = idx
        return _INDEX[root].get(name)


def _closest(settings: Settings, kind: str, material, min_ratio: float = 0.90) -> Path | None:
    """The recorded entry for the same step whose prompt differs least (replay mode only).

    Retry prompts quote pytest output, which can drift between runs (ordering, repr
    truncation). Same kind, same `extra` (attempt and previous patch) and a prompt at least
    90 % alike identify the same step.
    """
    best, best_ratio = None, min_ratio
    prompt = material.get("prompt", "")
    for f in (settings.replay / kind).glob("*.json"):
        try:
            other = json.loads(f.read_text())["material"]
        except (OSError, ValueError, KeyError):
            continue
        if other.get("extra") != material.get("extra") or other.get("system") != material.get("system"):
            continue
        ratio = difflib.SequenceMatcher(None, other.get("prompt", ""), prompt, autojunk=False).quick_ratio()
        if ratio >= best_ratio:
            ratio = difflib.SequenceMatcher(None, other.get("prompt", ""), prompt, autojunk=False).ratio()
        if ratio >= best_ratio:
            best, best_ratio = f, ratio
    return best


def cached(settings: Settings, kind: str, material, produce: Callable[[], dict],
           label: str | None = None) -> dict:
    """Return the cached result for `material`, or produce, store and return it.

    The key is a hash of the (path-normalized) material. In replay mode a miss falls back
    to the entry recorded under the same label, i.e. the same call of the same task.
    """
    material = normalize(settings, material)
    key = _key(material)
    path = settings.replay / kind / f"{key}.json"
    if settings.llm_mode != "live" and path.exists():
        entry = json.loads(path.read_text())
        if label and not entry.get("label"):
            entry["label"] = label
            path.write_text(json.dumps(entry, indent=1))
        return entry["result"]
    if settings.llm_mode == "replay":
        alt = _closest(settings, kind, material)
        if alt is None and label:
            alt = _by_label(settings, label)
        if alt is not None:
            log("llm", f"{kind}: prompt changed since recording; replaying {label}")
            return json.loads(alt.read_text())["result"]
        miss = settings.work / "replay-misses" / f"{(label or key).replace('/', '__')}.json"
        miss.parent.mkdir(parents=True, exist_ok=True)
        miss.write_text(json.dumps({"kind": kind, "label": label, "material": material}, indent=1))
        raise ReplayMiss(f"no replay entry for {kind}/{key} ({label}); prompt saved to {miss}")
    result = produce()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"kind": kind, "label": label, "material": material,
                                "result": result}, indent=1))
    return result


def _claude_bin() -> str:
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("the `claude` CLI is not installed; install Claude Code or use --replay")
    return exe


def _env() -> dict:
    env = dict(os.environ)
    env.pop("CLAUDECODE", None)  # allow running from inside a Claude Code session
    return env


def complete(settings: Settings, kind: str, prompt: str, system: str | None = None,
             scope: str = "") -> str:
    """A plain text completion, no tools."""

    def produce():
        cmd = [_claude_bin(), "-p", prompt, "--output-format", "json", "--tools", "",
               "--no-session-persistence", "--strict-mcp-config"]
        if system:
            cmd += ["--append-system-prompt", system]
        if settings.model:
            cmd += ["--model", settings.model]
        log("llm", f"{kind}: calling Claude ({len(prompt)} chars)")
        out = run(cmd, env=_env(), timeout=900)
        data = json.loads(out.stdout)
        if data.get("is_error"):
            raise RuntimeError(f"Claude returned an error: {data.get('result')}")
        return {"text": data["result"], "cost_usd": data.get("total_cost_usd")}

    material = {"prompt": prompt, "system": system, "model": settings.model}
    lab = label(scope, kind) if scope else None
    return cached(settings, kind, material, produce, label=lab)["text"]


def code_agent(settings: Settings, kind: str, prompt: str, workdir: Path,
               material_extra, collect: Callable[[], dict], python_bin: Path,
               env_extra: dict | None = None, scope: str = "") -> dict:
    """Run Claude Code as an agent inside `workdir`, then `collect()` its result.

    The cache stores what `collect` returned (e.g. the patch), so replay does not
    need to run the agent.
    """

    def produce():
        allowed = ",".join([
            "Read", "Edit", "Write", "Glob", "Grep",
            f"Bash({python_bin} -m pytest:*)", f"Bash({python_bin}:*)",
            "Bash(git diff:*)", "Bash(git status:*)",
        ])
        cmd = [_claude_bin(), "-p", prompt, "--output-format", "json",
               "--permission-mode", "acceptEdits", "--allowedTools", allowed,
               "--no-session-persistence", "--strict-mcp-config", "--max-turns", "60"]
        if settings.model:
            cmd += ["--model", settings.model]
        log("llm", f"{kind}: running Claude Code in {workdir.name}")
        env = _env()
        env.update(env_extra or {})
        out = run(cmd, cwd=workdir, env=env, timeout=1800, check=False)
        try:
            data = json.loads(out.stdout)
        except json.JSONDecodeError:
            data = {"result": out.stdout[-2000:], "is_error": True}
        result = collect()
        result["agent_summary"] = (data.get("result") or "")[-3000:]
        result["cost_usd"] = data.get("total_cost_usd")
        return result

    material = {"prompt": prompt, "extra": material_extra, "model": settings.model}
    lab = label(scope, kind) if scope else None
    return cached(settings, kind, material, produce, label=lab)
