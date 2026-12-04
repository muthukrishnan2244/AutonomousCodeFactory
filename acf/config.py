"""Settings for the whole pipeline. Everything that pins a result lives here."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CLICK_URL = "https://github.com/pallets/click"
CLICK_TAG = "8.5.1"
CLICK_COMMIT = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"

# python:3.12-slim, pinned by digest. mirror.gcr.io serves Docker Hub's official
# images unchanged and is not rate limited the way registry-1.docker.io is.
BASE_IMAGE = os.environ.get(
    "ACF_BASE_IMAGE",
    "mirror.gcr.io/library/python:3.12-slim"
    "@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016",
)
PYTEST_VERSION = "8.4.1"
# pytest, its dependencies and click's build backend, vendored into every task image
# so that building it needs no network.
TEST_WHEELS = ["flit_core==3.12.0", "pytest==8.4.1", "iniconfig==2.3.1", "packaging==26.4", "pluggy==1.7.0", "pygments==2.21.0"]


@dataclass
class Settings:
    root: Path = ROOT
    cache: Path = ROOT / ".cache"
    work: Path = ROOT / "work"
    tasks: Path = ROOT / "tasks"
    evidence: Path = ROOT / "evidence"
    replay: Path = ROOT / "replay"
    # How the LLM cache is used: auto (hit, else call), replay (hit or fail), live (always call).
    llm_mode: str = os.environ.get("ACF_LLM_MODE", "auto")
    model: str | None = os.environ.get("ACF_MODEL") or None
    max_retries: int = 3
    mutation_threshold: float = 0.80
    max_mutants: int = 40
    test_strengthen_rounds: int = 2
    harbor_reruns: int = 3
    extra: dict = field(default_factory=dict)

    @property
    def click_src(self) -> Path:
        return self.cache / "click-src"

    @property
    def check_venv(self) -> Path:
        return self.cache / "check-venv"

    @property
    def check_python(self) -> Path:
        return self.check_venv / "bin" / "python"
