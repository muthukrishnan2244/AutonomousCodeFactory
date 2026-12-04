# Result.expect(): assert exit code and output with a readable diff

Add a `Result.expect()` method to `click.testing.Result` that checks the exit code, the combined output, stdout and stderr of a `CliRunner.invoke` call in one step. When a check fails, it raises an `AssertionError` with a readable message. For output mismatches the message is a unified diff. For exit-code mismatches it shows the captured output and any unhandled exception. A failing test then explains itself without extra print statements.

## API

New method on the existing class `click.testing.Result`:

    Result.expect(
        exit_code: int | None = 0,
        *,
        output: str | None = None,
        stdout: str | None = None,
        stderr: str | None = None,
    ) -> Result

- `exit_code` is positional-or-keyword. `output`, `stdout` and `stderr` are keyword-only.
- A value of `None` means "skip this check".
- If every requested check passes, the method returns the same `Result` object (`result.expect() is result`), so it can be chained: `runner.invoke(cli, []).expect(output="hi\n")`.

## Behavior

1. **Check order.** Checks run in this fixed order: `exit_code`, `output`, `stdout`, `stderr`. Only the first failing check raises. For example, if the exit code is wrong and the output is also wrong, the exit-code error is raised.

2. **Exit-code check.** It fails when `exit_code` is not `None` and `result.exit_code != exit_code`. It raises `AssertionError` with this exact message:

   `"Expected exit code {expected}, got {actual}.\n\nOutput:\n{result.output}"`

   Example: a command prints `"boom\n"` and calls `ctx.exit(2)`. Then `result.expect(0)` raises with the message exactly `"Expected exit code 0, got 2.\n\nOutput:\nboom\n"`. The output is appended verbatim.

3. **Unhandled exception.** If the exit-code check fails, `result.exception` is set, and that exception is not a `SystemExit`, then `"\n\nException: {type(exc).__name__}: {exc}"` is appended to the message from item 2. The original exception is also chained as the `AssertionError`'s `__cause__`.

   Example: a command raises `ValueError("bad")`, so the exit code is 1 and there is no output. Then `result.expect(0)` raises with the message exactly `"Expected exit code 0, got 1.\n\nOutput:\n\n\nException: ValueError: bad"`, and `err.__cause__` is that `ValueError` instance.

4. **Skipping the exit code.** `exit_code=None` skips the exit-code check. Example: a command prints `"x\n"` and exits with code 3. Then `result.expect(None, output="x\n")` does not raise and returns `result`.

5. **Output check.** When `output` is not `None`, it is compared with `result.output` using exact string equality. On mismatch, `AssertionError` is raised with this exact message:

   `"Output does not match expected:\n" + "\n".join(difflib.unified_diff(expected.splitlines(), actual.splitlines(), fromfile="expected", tofile="actual", lineterm=""))`

   Example: expected `"a\nb\n"` and actual `"a\nc\n"` give exactly:

   `"Output does not match expected:\n--- expected\n+++ actual\n@@ -1,2 +1,2 @@\n a\n-b\n+c"`

6. **Empty line diff.** The strings can differ while the line diff above is empty (for example, they differ only in a trailing newline). In that case the text after the header line is `"- " + repr(expected) + "\n+ " + repr(actual)`.

   Example: expected `"hi"` and actual `"hi\n"` give exactly `"Output does not match expected:\n- 'hi'\n+ 'hi\\n'"` (as a Python literal).

7. **Stdout and stderr checks.** `stdout=` compares against `result.stdout` and `stderr=` compares against `result.stderr`. Both use exact equality and the same diff format as items 5 and 6, including the empty-diff fallback. The header lines are:
   - `"Stdout does not match expected:"`
   - `"Stderr does not match expected:"`

   Example: a command calls `click.echo("err", err=True)`.
   - `result.expect(stderr="err\n")` passes and returns `result`.
   - `result.expect(stderr="nope\n")` raises `AssertionError` whose message starts with `"Stderr does not match expected:\n--- expected\n+++ actual"`.

8. **Exception types.** The only exception `expect()` raises for a failed check is `AssertionError`. When all checks pass, nothing is raised.

## Constraints

- Keep all existing behavior and existing tests passing. Do not change how `Result.output`, `Result.stdout`, `Result.stderr`, `Result.exit_code` or `Result.exception` behave.
- Add no new dependencies. The standard library (e.g. `difflib`) is fine.
- Edit only files under `src/click/`.
