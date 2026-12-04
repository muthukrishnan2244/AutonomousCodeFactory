"""Stage 5: Claude Code implements the feature; the result is a patch to src/click/."""

from __future__ import annotations

from pathlib import Path

from ..config import Settings
from ..llm import code_agent
from ..repo import apply_patch, diff, reset

PROMPT = """You are working in a checkout of the click library (current directory).
Implement the feature described below, inside src/click/ only.

{instruction}

How to work:
- Read the relevant parts of src/click/ first and follow click's existing style (type hints, docstrings).
- Export new public names from src/click/__init__.py when the statement says they are public.
- Verify with: `{python} -m pytest tests -q -x` (PYTHONPATH is already set to src). All existing tests must keep passing.
- You may write throwaway test files to try the feature; anything outside src/click/ is discarded.
- Do not edit existing tests. Do not add dependencies.
{feedback}
When done, reply with a two-line summary of what you changed."""

FEEDBACK = """
A previous attempt is already applied to src/click/. It failed verification:

{error}

Fix the implementation so it meets the statement exactly. If you believe a check above
contradicts the statement, follow the statement and say so in your summary."""


def generate(settings: Settings, repo: Path, instruction: str, attempt: int = 0,
             previous_patch: str = "", error: str = "") -> dict:
    reset(repo)
    if previous_patch:
        apply_patch(repo, previous_patch)
    feedback = FEEDBACK.format(error=error) if error else ""
    python = settings.check_python
    prompt = PROMPT.format(instruction=instruction, python=python, feedback=feedback)

    def collect():
        return {"patch": diff(repo, ["src/click"])}

    result = code_agent(
        settings, "solution", prompt, repo,
        material_extra={"attempt": attempt, "previous_patch": previous_patch},
        collect=collect, python_bin=python,
        env_extra={"PYTHONPATH": str(repo / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
        scope=repo.parent.name,
    )
    reset(repo)
    return result
