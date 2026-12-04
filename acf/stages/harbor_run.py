"""Stage 10: run each task in Harbor with the nop and oracle agents and keep the evidence.

evidence/<slug>/<agent>/result.json        Harbor's job result
evidence/<slug>/<agent>/trial-N/           each trial's reward.txt, evaluation.txt, test.sh output
evidence/<slug>/summary.json               rewards per agent, pass/fail
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from ..config import Settings
from ..util import log, run, write_json

EXPECTED = {"nop": 0.0, "oracle": 1.0}


def _harbor() -> list[str]:
    exe = shutil.which("harbor")
    if exe:
        return [exe]
    local = Path(sys.executable).parent / "harbor"
    if local.exists():
        return [str(local)]
    raise RuntimeError("Harbor is not installed: pip install 'harbor>=0.28'")


def _newest(d: Path) -> Path:
    return max((p for p in d.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)


def run_agent(settings: Settings, task: Path, agent: str, reruns: int) -> dict:
    jobs = settings.evidence / "jobs" / task.name / agent
    jobs.mkdir(parents=True, exist_ok=True)
    cmd = [*_harbor(), "run", "-p", str(task), "-a", agent, "-o", str(jobs),
           "-k", str(reruns), "-n", str(min(reruns, 3)), "-q"]
    proc = run(cmd, timeout=3600, check=False)
    if not any(jobs.iterdir()):
        raise RuntimeError(f"harbor produced no job:\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")
    job = _newest(jobs)
    result = json.loads((job / "result.json").read_text())

    rewards, errors = [], []
    out = settings.evidence / task.name / agent
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copy2(job / "result.json", out / "result.json")
    trials = sorted(p for p in job.iterdir() if p.is_dir())
    for n, trial in enumerate(trials, 1):
        tdir = out / f"trial-{n}"
        tdir.mkdir()
        tres = json.loads((trial / "result.json").read_text()) if (trial / "result.json").exists() else {}
        reward_file = trial / "verifier" / "reward.txt"
        reward = float(reward_file.read_text().strip()) if reward_file.exists() else None
        rewards.append(reward)
        if tres.get("exception_info"):
            errors.append(tres["exception_info"].get("exception_message", "error"))
        for name in ("reward.txt", "evaluation.txt", "test-stdout.txt"):
            if (trial / "verifier" / name).exists():
                shutil.copy2(trial / "verifier" / name, tdir / name)
        write_json(tdir / "trial.json", {
            "trial": trial.name, "reward": reward,
            "exception": (tres.get("exception_info") or {}).get("exception_message"),
        })
    ok = len(rewards) == reruns and all(r == EXPECTED[agent] for r in rewards)
    return {"agent": agent, "rewards": rewards, "expected": EXPECTED[agent], "ok": ok,
            "errors": errors, "job": job.name}


def verify(settings: Settings, task: Path, reruns: int | None = None) -> dict:
    reruns = reruns or settings.harbor_reruns
    summary = {"task": task.name, "reruns": reruns}
    for agent in ("nop", "oracle"):
        log("10 harbor", f"{task.name}: {agent} × {reruns}")
        summary[agent] = run_agent(settings, task, agent, reruns)
        log("10 harbor", f"{task.name}: {agent} rewards {summary[agent]['rewards']}")
    summary["verified"] = summary["nop"]["ok"] and summary["oracle"]["ok"]
    write_json(settings.evidence / task.name / "summary.json", summary)
    return summary
