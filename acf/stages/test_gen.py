"""Stage 6: hidden fail-to-pass tests, written against the statement."""

from __future__ import annotations

import ast
from pathlib import Path

from ..config import Settings
from ..llm import complete
from ..util import extract_block

SYSTEM = (
    "You write hidden pytest tests for coding-agent benchmarks. Tests check behavior the task "
    "statement specifies, through click's public API, so any correct implementation passes."
)

PROMPT = """Write the hidden test file `{filename}` for this click feature task.

## Task statement
{instruction}

## Reference implementation (one correct solution; do not test its private details)
```diff
{patch}
```

## Style of click's own tests (tests/conftest.py provides a `runner` fixture: click.testing.CliRunner)
```python
{example}
```

Requirements:
- 10 to 16 small test functions, each named for the behavior it checks; use pytest.mark.parametrize where natural.
- Cover every numbered behavior in the statement, both the happy paths and every error case, asserting exact
  values, exit codes and the error text the statement specifies (exactly or as a substring, as it says).
- Check boundaries (off-by-one limits, empty input, defaults, combinations), so that a subtly wrong
  implementation fails at least one test.
- Only use public API named in the statement or already in click. Access new names inside the test
  functions (e.g. `click.Duration`), not at import time, so each test fails on its own without the feature.
- Every test must fail on click without the feature and pass with any implementation that follows the statement.
- No network, no sleeping, no files outside tmp_path; no warnings (click runs pytest with -W error).
{feedback}
Return only the Python file, in a ```python block."""

FEEDBACK_FAIL = """
## Your previous version had problems
```python
{previous}
```
{error}
Fix these problems and return the whole corrected file."""

FEEDBACK_MUTANTS = """
## Make the tests stronger
Your previous version (below) passes on the reference solution, but these deliberately broken
versions of the solution were NOT caught by any test. Add or sharpen tests, within what the statement
specifies, so that each of them fails. Keep every existing test that is correct.
```python
{previous}
```
Surviving mutants (each is a small change to the reference solution):
{mutants}
"""


def test_filename(slug: str) -> str:
    return f"tests/test_acf_{slug.replace('-', '_')}.py"


def generate(settings: Settings, repo: Path, slug: str, instruction: str, patch: str,
             previous: str = "", error: str = "", mutants: list[str] | None = None) -> str:
    example = (repo / "tests" / "test_options.py").read_text().splitlines()[:60]
    feedback = ""
    if mutants:
        feedback = FEEDBACK_MUTANTS.format(previous=previous, mutants="\n\n".join(mutants))
    elif error:
        feedback = FEEDBACK_FAIL.format(previous=previous, error=error)
    prompt = PROMPT.format(
        filename=test_filename(slug), instruction=instruction, patch=patch,
        example="\n".join(example), feedback=feedback,
    )
    code = extract_block(complete(settings, "tests", prompt, SYSTEM, scope=slug), "python")
    ast.parse(code)  # fail early on a syntax error
    return code
