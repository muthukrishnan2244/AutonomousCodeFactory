"""Stage 7: nop must score 0.0 and oracle 1.0, checked locally before Harbor.

nop    = the pinned commit as is, plus the hidden tests: every hidden test must fail.
oracle = the pinned commit + solution patch: every hidden test passes, and every test
         that passed before still passes.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..config import Settings
from ..pytest_run import pytest, tail
from ..repo import apply_patch, reset


@dataclass
class CheckResult:
    ok: bool
    kind: str = ""  # nop | oracle | p2p | collect | patch
    error: str = ""
    fail_to_pass: list[str] = field(default_factory=list)
    pass_to_pass: list[str] = field(default_factory=list)
    nop_passed: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def check(settings: Settings, repo: Path, patch: str, test_file: str, test_code: str,
          baseline_passing: list[str]) -> CheckResult:
    py = settings.check_python

    # oracle
    reset(repo)
    try:
        apply_patch(repo, patch)
    except RuntimeError as e:
        return CheckResult(False, "patch", f"The solution patch does not apply:\n{e}")
    (repo / test_file).write_text(test_code)
    oracle = pytest(py, repo, ["tests"], timeout=900)
    hidden = sorted(i for i in oracle.outcomes if i.startswith(test_file + "::"))
    if not hidden:
        reset(repo)
        return CheckResult(False, "collect", "No hidden test was collected:\n" + tail(oracle.output, 4000))
    bad_hidden = oracle.failed(hidden)
    broke = [t for t in baseline_passing if oracle.outcomes.get(t) != "passed"]
    if bad_hidden or broke or oracle.timed_out:
        reset(repo)
        out = _rerun_for_output(settings, repo, patch, test_file, test_code, bad_hidden + broke[:20])
        kind = "oracle" if bad_hidden else "p2p"
        msg = []
        if bad_hidden:
            msg.append(f"With the solution applied, {len(bad_hidden)} hidden test(s) fail: {bad_hidden}")
        if broke:
            msg.append(f"The solution breaks {len(broke)} existing test(s), e.g. {broke[:10]}")
        if oracle.timed_out:
            msg.append("The test run timed out.")
        return CheckResult(False, kind, "\n".join(msg) + "\n\npytest output:\n" + tail(out, 6000))

    # nop
    reset(repo)
    (repo / test_file).write_text(test_code)
    nop = pytest(py, repo, [test_file], timeout=300)
    reset(repo)
    nop_passed = [i for i in hidden if nop.outcomes.get(i) == "passed"]
    if nop_passed:
        return CheckResult(
            False, "nop",
            f"These hidden tests PASS on click without the feature, so they do not test it: {nop_passed}",
            nop_passed=nop_passed,
        )
    return CheckResult(True, fail_to_pass=hidden, pass_to_pass=list(baseline_passing))


def _rerun_for_output(settings, repo, patch, test_file, test_code, ids) -> str:
    """Re-run just the failing tests to get focused output for the retry prompt."""
    reset(repo)
    apply_patch(repo, patch)
    (repo / test_file).write_text(test_code)
    run = pytest(settings.check_python, repo, ids[:40], timeout=300)
    reset(repo)
    return run.output
