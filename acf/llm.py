"""LLM access through the Claude Code CLI, with a replay cache.

Every call is keyed by a hash of what was asked. Results are stored under
replay/<kind>/<hash>.json, which is committed, so `--replay` rebuilds every task
without network access or an API key.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Callable

from .config import Settings
from .util import log, run


class ReplayMiss(RuntimeError):
    pass


ROOT_TOKEN = "<ROOT>"


_DURATION = re.compile(r" in \d+(?:\.\d+)?s\b")
# pytest's "Differing items" listing of two dicts: its order follows the hash seed and it is
# truncated by length, so the same failure prints differently from run to run.
_DICT_ITEMS = re.compile(r"^E\s+\{.*\n?", re.M)


def _portable(material, root: Path):
    """`material` with what varies between machines and runs normalised.

    Prompts mention paths inside the checkout (e.g. the test venv's python), and retry
    prompts quote pytest output, whose timings and dict-diff listings change between runs.
    Without this the replay cache would only hit in the same directory on the same run.
    """
    if isinstance(material, dict):
        return {k: _portable(v, root) for k, v in material.items()}
    if isinstance(material, list):
        return [_portable(v, root) for v in material]
    if isinstance(material, str):
        text = material.replace(str(root), ROOT_TOKEN)
        return _DICT_ITEMS.sub("", _DURATION.sub(" in <T>s", text))
    return material


def _key(material) -> str:
    blob = json.dumps(material, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:24]


def cached(settings: Settings, kind: str, material, produce: Callable[[], dict]) -> dict:
    """Return the cached result for `material`, or produce, store and return it."""
    material = _portable(material, settings.root)
    key = _key(material)
    path = settings.replay / kind / f"{key}.json"
    if settings.llm_mode != "live" and path.exists():
        return json.loads(path.read_text())["result"]
    if settings.llm_mode == "replay":
        raise ReplayMiss(f"no replay entry for {kind}/{key}")
    result = produce()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"kind": kind, "material": material, "result": result}, indent=1))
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


def complete(settings: Settings, kind: str, prompt: str, system: str | None = None) -> str:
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
    return cached(settings, kind, material, produce)["text"]


def code_agent(settings: Settings, kind: str, prompt: str, workdir: Path,
               material_extra, collect: Callable[[], dict], python_bin: Path,
               env_extra: dict | None = None) -> dict:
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
    return cached(settings, kind, material, produce)
