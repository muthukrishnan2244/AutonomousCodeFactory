"""The pinned click checkout, per-task worktrees and the venv tests run in."""

from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path

from .config import CLICK_COMMIT, CLICK_TAG, CLICK_URL, PYTEST_VERSION, TEST_WHEELS, Settings
from .util import log, run


def ensure_click(settings: Settings) -> Path:
    src = settings.click_src
    if not (src / ".git").exists():
        log("setup", f"cloning {CLICK_URL}")
        settings.cache.mkdir(parents=True, exist_ok=True)
        run(["git", "clone", "--quiet", CLICK_URL, str(src)], timeout=600)
    have = run(["git", "cat-file", "-t", CLICK_COMMIT], cwd=src, check=False)
    if have.returncode != 0:
        run(["git", "fetch", "--quiet", "--tags", "origin"], cwd=src, timeout=600)
    run(["git", "checkout", "--quiet", "--detach", CLICK_COMMIT], cwd=src)
    return src


def ensure_check_venv(settings: Settings) -> Path:
    """A venv with pytest only: click is put on PYTHONPATH from each worktree."""
    py = settings.check_python
    if not py.exists():
        log("setup", "creating the test venv")
        if shutil.which("uv"):
            run(["uv", "venv", "-q", "-p", "3.12", str(settings.check_venv)], timeout=600)
            run(["uv", "pip", "install", "-q", "-p", str(py), f"pytest=={PYTEST_VERSION}"], timeout=600)
        else:
            run(["python3", "-m", "venv", str(settings.check_venv)], timeout=600)
            run([str(py), "-m", "pip", "install", "-q", f"pytest=={PYTEST_VERSION}"], timeout=600)
    # click's own tests read importlib.metadata.version("click"); the code itself comes
    # from each worktree via PYTHONPATH, so only the metadata is installed here.
    site = run([str(py), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"]).stdout.strip()
    dist = Path(site) / f"click-{CLICK_TAG}.dist-info"
    if not dist.exists():
        dist.mkdir(parents=True)
        (dist / "METADATA").write_text(f"Metadata-Version: 2.1\nName: click\nVersion: {CLICK_TAG}\n")
        (dist / "RECORD").write_text("")
    return py


_GIT_LOCK = threading.Lock()


def worktree(settings: Settings, task_id: str, name: str = "repo") -> Path:
    """A clean checkout of the pinned commit for one task."""
    with _GIT_LOCK:
        return _worktree(settings, task_id, name)


def _worktree(settings: Settings, task_id: str, name: str) -> Path:
    dest = settings.work / task_id / name
    src = ensure_click(settings)
    if dest.exists():
        run(["git", "worktree", "remove", "--force", str(dest)], cwd=src, check=False)
        shutil.rmtree(dest, ignore_errors=True)
    run(["git", "worktree", "prune"], cwd=src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    run(["git", "worktree", "add", "--quiet", "--detach", str(dest), CLICK_COMMIT], cwd=src)
    return dest


def reset(repo: Path) -> None:
    run(["git", "checkout", "--quiet", "--", "."], cwd=repo)
    run(["git", "clean", "-fdq"], cwd=repo)


def apply_patch(repo: Path, patch: str) -> None:
    if not patch.strip():
        return
    run(["git", "apply", "--whitespace=nowarn", "-"], cwd=repo, input=patch)


def diff(repo: Path, paths: list[str]) -> str:
    run(["git", "add", "-A", "--", *paths], cwd=repo)
    out = run(["git", "diff", "--cached", "--", *paths], cwd=repo).stdout
    run(["git", "reset", "--quiet"], cwd=repo)
    return out


def test_env(repo: Path) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(repo / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONHASHSEED"] = "0"  # stable pytest output, so retry prompts are reproducible
    env.pop("PYTEST_ADDOPTS", None)
    return env


def ensure_wheels(settings: Settings) -> Path:
    """Pure-Python wheels for pytest and its dependencies (copied into task images)."""
    dest = settings.cache / "wheels"
    want = {w.split("==")[0] for w in TEST_WHEELS}
    have = {p.name.split("-")[0].lower() for p in dest.glob("*.whl")} if dest.exists() else set()
    if not want <= have:
        log("setup", "downloading pytest wheels for task images")
        dest.mkdir(parents=True, exist_ok=True)
        run(["python3", "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:",
             "--python-version", "3.12", "-d", str(dest), *TEST_WHEELS], timeout=600)
    return dest
