"""Stage 9: write a Harbor task folder.

tasks/<slug>/
  task.toml, instruction.md
  environment/Dockerfile          offline build: click source + vendored pytest wheels
  environment/click/              click at the pinned commit (git archive)
  environment/wheels/             pytest and its dependencies
  solution/solve.sh               copies the patched files over /app
  solution/files/...              the patched files;  solution/solution.patch for reading
  tests/test.sh                   restores pristine tests, adds the hidden file, scores
  tests/config.json               FAIL_TO_PASS / PASS_TO_PASS
  tests/<hidden test file>, tests/evaluate.py, tests/acf_report.py, tests/upstream_tests/
"""

from __future__ import annotations

import io
import json
import shutil
import tarfile
from pathlib import Path

from ..config import BASE_IMAGE, CLICK_COMMIT, CLICK_TAG, Settings
from ..repo import apply_patch, ensure_wheels, reset
from ..util import run, write_json

PLUGIN = Path(__file__).resolve().parent.parent / "pytest_plugin" / "acf_report.py"

DOCKERFILE = """FROM {image}

# No network is needed to build: click, pytest and flit_core are copied in.
WORKDIR /app
COPY wheels/ /opt/wheels/
RUN pip install --no-cache-dir --no-index --find-links /opt/wheels pytest==8.4.1
COPY click/ /app/
RUN pip install --no-cache-dir --no-index --find-links /opt/wheels -e /app && rm -rf /opt/wheels
ENV PYTHONDONTWRITEBYTECODE=1
"""

SOLVE = """#!/bin/bash
# Reference solution: copy the patched files over the checkout.
# solution.patch beside this script shows the same change as a diff.
set -euo pipefail
cp -r /solution/files/. /app/
echo "applied reference solution"
"""

TEST_SH = """#!/bin/bash
# Score: 1 only if every FAIL_TO_PASS and PASS_TO_PASS test passes.
set -uo pipefail
mkdir -p /logs/verifier
cd /app
# Pristine copies of click's own tests, plus the hidden tests for this task.
rm -rf /app/tests
cp -r /tests/upstream_tests /app/tests
cp /tests/{hidden} /app/tests/
export PYTHONPATH="/app/src:/tests"
export ACF_REPORT=/logs/verifier/results.json
python -m pytest -p acf_report -p no:cacheprovider -q -o console_output_style=classic tests \\
  > /logs/verifier/pytest.log 2>&1
python /tests/evaluate.py /tests/config.json /logs/verifier/results.json \\
  > /logs/verifier/reward.txt 2> /logs/verifier/evaluation.txt
cat /logs/verifier/evaluation.txt
echo "reward: $(cat /logs/verifier/reward.txt)"
"""

EVALUATE = '''"""Print 1 when every FAIL_TO_PASS and PASS_TO_PASS test passed, else 0."""
import json
import sys

config = json.load(open(sys.argv[1]))
try:
    results = json.load(open(sys.argv[2]))
except (OSError, ValueError):
    results = {}
bad = {}
for group in ("FAIL_TO_PASS", "PASS_TO_PASS"):
    missed = [t for t in config[group] if results.get(t) != "passed"]
    bad[group] = missed
    print(f"{group}: {len(config[group]) - len(missed)}/{len(config[group])} passed", file=sys.stderr)
    for t in missed[:20]:
        print(f"  not passed: {t} ({results.get(t, 'missing')})", file=sys.stderr)
print(1 if not any(bad.values()) else 0)
'''


def _archive(src_repo: Path, dest: Path, paths: list[str]) -> None:
    data = run(["git", "archive", "--format=tar", CLICK_COMMIT, *paths], cwd=src_repo, text_mode=False).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")


def package(settings: Settings, idea: dict, instruction: str, patch: str, test_file: str,
            test_code: str, check: dict, mutation: dict, repo: Path) -> Path:
    slug = idea["slug"]
    task = settings.tasks / slug
    if task.exists():
        shutil.rmtree(task)
    env, sol, tests = task / "environment", task / "solution", task / "tests"
    for d in (env, sol, tests):
        d.mkdir(parents=True)

    src = settings.click_src
    _archive(src, env / "click", ["src", "tests", "pyproject.toml", "README.md", "LICENSE.txt", "CHANGES.md"])
    shutil.copytree(ensure_wheels(settings), env / "wheels")
    (env / "Dockerfile").write_text(DOCKERFILE.format(image=BASE_IMAGE))

    # solution: patched copies of the touched files
    reset(repo)
    apply_patch(repo, patch)
    changed = run(["git", "status", "--porcelain", "--", "src"], cwd=repo).stdout.split("\n")
    for line in filter(None, changed):
        rel = line[3:].strip()
        target = repo / rel
        if target.is_file():
            out = sol / "files" / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, out)
        elif target.is_dir():
            shutil.copytree(target, sol / "files" / rel, dirs_exist_ok=True)
    reset(repo)
    (sol / "solution.patch").write_text(patch)
    (sol / "solve.sh").write_text(SOLVE)

    hidden_name = Path(test_file).name
    (tests / hidden_name).write_text(test_code)
    _archive(src, tests / "_tmp", ["tests"])
    (tests / "_tmp" / "tests").rename(tests / "upstream_tests")
    (tests / "_tmp").rmdir()
    shutil.copy2(PLUGIN, tests / "acf_report.py")
    (tests / "evaluate.py").write_text(EVALUATE)
    (tests / "test.sh").write_text(TEST_SH.format(hidden=hidden_name))
    write_json(tests / "config.json", {
        "instance_id": f"click-{slug}",
        "repo": "pallets/click",
        "base_commit": CLICK_COMMIT,
        "FAIL_TO_PASS": check["fail_to_pass"],
        "PASS_TO_PASS": check["pass_to_pass"],
    })
    for f in (sol / "solve.sh", tests / "test.sh"):
        f.chmod(0o755)

    (task / "instruction.md").write_text(instruction)
    (task / "task.toml").write_text(_task_toml(idea, check, mutation))
    write_json(task / "metadata.json", {
        "idea": {k: v for k, v in idea.items() if k != "dropped"},
        "click": {"tag": CLICK_TAG, "commit": CLICK_COMMIT},
        "fail_to_pass": len(check["fail_to_pass"]),
        "pass_to_pass": len(check["pass_to_pass"]),
        "mutation": {k: mutation[k] for k in ("mutants_made", "mutants_run", "killed", "score")},
    })
    return task


def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def _task_toml(idea: dict, check: dict, mutation: dict) -> str:
    kw = ", ".join(_toml_str(k) for k in ["click", "python", "cli", "feature", idea["dimension"]])
    return f"""schema_version = "1.4"
artifacts = []

[task]
name = {_toml_str("acf/click-" + idea["slug"])}
version = "1.0.0"
description = {_toml_str(idea.get("summary", idea["title"]))}
authors = []
keywords = [{kw}]

[metadata]
title = {_toml_str(idea["title"])}
difficulty = {_toml_str(idea.get("difficulty", "medium"))}
category = "feature"
repo = "pallets/click"
base_commit = "{CLICK_COMMIT}"
click_version = "{CLICK_TAG}"
dimension = {_toml_str(idea["dimension"])}
fail_to_pass = {len(check["fail_to_pass"])}
pass_to_pass = {len(check["pass_to_pass"])}
mutation_score = {mutation["score"]}

[verifier]
timeout_sec = 900.0

[verifier.env]

[agent]
timeout_sec = 3600.0

[environment]
build_timeout_sec = 900.0
os = "linux"
cpus = 1
memory_mb = 2048
mcp_servers = []

[environment.env]

[solution.env]
"""
