"""Pre-flight checks: say plainly what is missing before a long run starts."""

from __future__ import annotations

import shutil
import subprocess
import sys

from .config import Settings


def _ok(cmd: list[str]) -> tuple[bool, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        lines = (p.stdout.strip() or p.stderr.strip()).splitlines()
        return p.returncode == 0, lines[0] if lines else ""
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)


def checks(settings: Settings, need_llm: bool, need_harbor: bool) -> list[tuple[str, bool, str]]:
    out = []
    out.append(("Python >= 3.12", sys.version_info >= (3, 12), sys.version.split()[0]))
    out.append(("git", shutil.which("git") is not None, shutil.which("git") or "not found"))
    if need_harbor:
        ok, info = _ok(["docker", "info", "--format", "{{.ServerVersion}}"])
        out.append(("Docker daemon running", ok,
                    f"server {info}" if ok else "start Docker Desktop / the docker service"))
        harbor = shutil.which("harbor") or (str(__import__("pathlib").Path(sys.executable).parent / "harbor"))
        ok, info = _ok([harbor, "--version"])
        out.append(("Harbor installed", ok, info if ok else "run: make setup"))
    if need_llm:
        ok, info = _ok(["claude", "--version"])
        out.append(("Claude Code CLI (live generation)", ok,
                    info if ok else "install Claude Code and log in, or use --replay"))
    return out


def preflight(settings: Settings, need_llm: bool, need_harbor: bool) -> bool:
    rows = checks(settings, need_llm, need_harbor)
    bad = [r for r in rows if not r[1]]
    for name, ok, info in rows:
        print(f"  [{'ok' if ok else 'MISSING'}] {name}: {info}", file=sys.stderr)
    if bad:
        print("\nFix the items marked MISSING, then run again.", file=sys.stderr)
    return not bad
