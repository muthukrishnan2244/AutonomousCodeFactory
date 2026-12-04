"""Run pytest inside a click worktree and read back per-test outcomes."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent / "pytest_plugin"


@dataclass
class TestRun:
    outcomes: dict[str, str]
    output: str
    returncode: int
    timed_out: bool = False

    def failed(self, ids=None) -> list[str]:
        ids = self.outcomes.keys() if ids is None else ids
        return [i for i in ids if self.outcomes.get(i) != "passed"]

    def passed(self) -> list[str]:
        return [i for i, o in self.outcomes.items() if o == "passed"]


def _limit_memory(mb: int):
    def apply():
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_AS, (mb * 1024 * 1024, mb * 1024 * 1024))
        except (ImportError, ValueError, OSError):
            pass  # not supported here (e.g. some macOS versions): run without a cap
    return apply


def pytest(python: Path, repo: Path, targets: list[str], timeout: int = 600,
           extra: list[str] | None = None, mem_limit_mb: int | None = None) -> TestRun:
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        report = tmp.name
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(repo / "src"), str(PLUGIN_DIR)])
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["ACF_REPORT"] = report
    env.pop("PYTEST_ADDOPTS", None)
    cmd = [str(python), "-m", "pytest", "-p", "acf_report", "-p", "no:cacheprovider",
           "-q", "--tb=short", "-o", "console_output_style=classic", *(extra or []), *targets]
    try:
        proc = subprocess.run(cmd, cwd=repo, env=env, capture_output=True, text=True, timeout=timeout,
                              preexec_fn=_limit_memory(mem_limit_mb) if mem_limit_mb else None)
        out, code, timed_out = proc.stdout + proc.stderr, proc.returncode, False
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        code, timed_out = -1, True
    try:
        outcomes = json.loads(Path(report).read_text() or "{}")
    except (OSError, json.JSONDecodeError):
        outcomes = {}
    finally:
        Path(report).unlink(missing_ok=True)
    return TestRun(outcomes=outcomes, output=out, returncode=code, timed_out=timed_out)


def tail(text: str, n: int = 6000) -> str:
    return text if len(text) <= n else "…\n" + text[-n:]
