"""Stage 4: write the task's instruction.md from an idea."""

from __future__ import annotations

import json

from ..config import CLICK_TAG, Settings
from ..llm import complete
from ..util import extract_block

SYSTEM = (
    "You write task statements for coding-agent benchmarks. A statement must be complete: "
    "an agent reading only it, plus the repository, can build exactly what the hidden tests check."
)

PROMPT = """Write instruction.md for this feature task on click {tag}.

The repository is checked out at /app (click's source is in /app/src/click). The agent must
implement the feature there. Hidden tests will import click and exercise the new public API.

Feature (JSON):
{idea}

Rules for the statement:
- Open with one short paragraph on what to build and why.
- Then a section "## API" with every new public name and its exact signature, defaults and where it is exported (e.g. `click.Duration`).
- Then "## Behavior" as a numbered list. Every behavior the tests may check must be here, with exact inputs, outputs and the exact text of each error message (state whether the message must match exactly or only contain a given phrase).
- Then "## Constraints": keep all existing behavior and tests passing; no new dependencies; edit only files under src/click/.
- Do not mention tests by name, and do not include an implementation.
- Plain Markdown, under 700 words.

Return only the Markdown, in a ```markdown block."""


def write_spec(settings: Settings, idea: dict) -> str:
    keep = {k: idea[k] for k in ("title", "summary", "new_api", "behaviors") if k in idea}
    text = complete(settings, "spec", PROMPT.format(tag=CLICK_TAG, idea=json.dumps(keep, indent=1)), SYSTEM,
                    scope=idea["slug"])
    md = extract_block(text, "markdown").strip()
    if not md.startswith("#"):
        md = f"# {idea['title']}\n\n{md}"
    return md + "\n"


REVISE = """The task statement below cannot be implemented without breaking click's existing tests.

## Statement
{instruction}

## What broke
{error}

Rewrite the statement so the feature keeps every existing test passing: drop or change only the
requirement that forces the breakage, keep everything else, and keep the same section layout.
Return only the Markdown, in a ```markdown block."""


def revise_spec(settings: Settings, instruction: str, error: str, slug: str = "") -> str:
    text = complete(settings, "spec_revise", REVISE.format(instruction=instruction, error=error[:5000]), SYSTEM,
                    scope=slug)
    md = extract_block(text, "markdown").strip()
    return md + "\n"
