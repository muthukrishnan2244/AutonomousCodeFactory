import difflib

import pytest

import click


def _diff(header, expected, actual):
    diff = "\n".join(
        difflib.unified_diff(
            expected.splitlines(),
            actual.splitlines(),
            fromfile="expected",
            tofile="actual",
            lineterm="",
        )
    )
    if not diff:
        diff = f"- {expected!r}\n+ {actual!r}"
    return f"{header}\n{diff}"


def _exit_cmd(text, code):
    @click.command()
    @click.pass_context
    def cli(ctx):
        if text:
            click.echo(text, nl=False)
        ctx.exit(code)

    return cli


def test_expect_default_passes_and_returns_same_result(runner):
    @click.command()
    def cli():
        click.echo("hi")

    result = runner.invoke(cli, [])
    assert result.expect() is result
    assert result.expect(0) is result
    assert result.expect(exit_code=0) is result
    assert runner.invoke(cli, []).expect(output="hi\n").output == "hi\n"


def test_expect_default_exit_code_is_zero(runner):
    result = runner.invoke(_exit_cmd("boom\n", 1), [])
    with pytest.raises(AssertionError) as exc_info:
        result.expect()
    assert str(exc_info.value) == "Expected exit code 0, got 1.\n\nOutput:\nboom\n"


@pytest.mark.parametrize(
    ("actual", "expected", "passes"),
    [(3, 3, True), (3, 2, False), (3, 4, False), (0, 1, False), (2, 0, False)],
)
def test_expect_exit_code_boundaries(runner, actual, expected, passes):
    result = runner.invoke(_exit_cmd("boom\n", actual), [])
    assert result.exit_code == actual
    if passes:
        assert result.expect(expected) is result
        assert result.expect(exit_code=expected) is result
    else:
        with pytest.raises(AssertionError) as exc_info:
            result.expect(expected)
        assert str(exc_info.value) == (
            f"Expected exit code {expected}, got {actual}.\n\nOutput:\nboom\n"
        )


def test_expect_exit_code_message_with_ctx_exit_has_no_exception(runner):
    result = runner.invoke(_exit_cmd("boom\n", 2), [])
    with pytest.raises(AssertionError) as exc_info:
        result.expect(0)
    message = str(exc_info.value)
    assert message == "Expected exit code 0, got 2.\n\nOutput:\nboom\n"
    assert "Exception:" not in message


def test_expect_exit_code_message_empty_output(runner):
    result = runner.invoke(_exit_cmd("", 5), [])
    with pytest.raises(AssertionError) as exc_info:
        result.expect(0)
    assert str(exc_info.value) == "Expected exit code 0, got 5.\n\nOutput:\n"


def test_expect_unhandled_exception_in_message_and_cause(runner):
    error = ValueError("bad")

    @click.command()
    def cli():
        raise error

    result = runner.invoke(cli, [])
    with pytest.raises(AssertionError) as exc_info:
        result.expect(0)
    err = exc_info.value
    assert type(err) is AssertionError
    assert str(err) == (
        "Expected exit code 0, got 1.\n\nOutput:\n\n\nException: ValueError: bad"
    )
    assert err.__cause__ is error


def test_expect_unhandled_exception_with_output(runner):
    @click.command()
    def cli():
        click.echo("partial")
        raise RuntimeError("oops")

    result = runner.invoke(cli, [])
    with pytest.raises(AssertionError) as exc_info:
        result.expect(2)
    assert str(exc_info.value) == (
        "Expected exit code 2, got 1.\n\nOutput:\npartial\n"
        "\n\nException: RuntimeError: oops"
    )
    assert isinstance(exc_info.value.__cause__, RuntimeError)


def test_expect_unhandled_exception_passes_when_exit_code_matches(runner):
    @click.command()
    def cli():
        raise ValueError("bad")

    result = runner.invoke(cli, [])
    assert result.expect(1) is result
    assert result.expect(None, output="") is result


def test_expect_exit_code_none_skips_check(runner):
    result = runner.invoke(_exit_cmd("x\n", 3), [])
    assert result.expect(None, output="x\n") is result
    assert result.expect(exit_code=None) is result


def test_expect_output_mismatch_exact_diff(runner):
    @click.command()
    def cli():
        click.echo("a\nc")

    result = runner.invoke(cli, [])
    assert result.expect(output="a\nc\n") is result
    with pytest.raises(AssertionError) as exc_info:
        result.expect(output="a\nb\n")
    assert str(exc_info.value) == (
        "Output does not match expected:\n--- expected\n+++ actual\n"
        "@@ -1,2 +1,2 @@\n a\n-b\n+c"
    )


@pytest.mark.parametrize(
    ("printed", "expected"),
    [("hi\n", "hi"), ("hi", "hi\n"), ("", "\r"), ("a\nb\n", "a\r\nb\n")],
)
def test_expect_output_empty_line_diff_falls_back_to_repr(runner, printed, expected):
    @click.command()
    def cli():
        click.echo(printed, nl=False)

    result = runner.invoke(cli, [])
    assert result.output == printed
    with pytest.raises(AssertionError) as exc_info:
        result.expect(output=expected)
    assert str(exc_info.value) == (
        f"Output does not match expected:\n- {expected!r}\n+ {printed!r}"
    )


def test_expect_output_trailing_newline_example(runner):
    @click.command()
    def cli():
        click.echo("hi")

    result = runner.invoke(cli, [])
    with pytest.raises(AssertionError) as exc_info:
        result.expect(output="hi")
    assert str(exc_info.value) == "Output does not match expected:\n- 'hi'\n+ 'hi\\n'"


def test_expect_stdout_and_stderr_pass(runner):
    @click.command()
    def cli():
        click.echo("out")
        click.echo("err", err=True)

    result = runner.invoke(cli, [])
    assert result.expect(stderr="err\n") is result
    assert result.expect(stdout="out\n") is result
    assert (
        result.expect(0, output=result.output, stdout="out\n", stderr="err\n")
        is result
    )


@pytest.mark.parametrize(
    ("kwarg", "header", "expected"),
    [
        ("stdout", "Stdout does not match expected:", "OUT\n"),
        ("stdout", "Stdout does not match expected:", "out"),
        ("stdout", "Stdout does not match expected:", ""),
        ("stderr", "Stderr does not match expected:", "nope\n"),
        ("stderr", "Stderr does not match expected:", "err"),
        ("stderr", "Stderr does not match expected:", "err\nmore\n"),
    ],
)
def test_expect_stdout_stderr_mismatch(runner, kwarg, header, expected):
    @click.command()
    def cli():
        click.echo("out")
        click.echo("err", err=True)

    result = runner.invoke(cli, [])
    actual = getattr(result, kwarg)
    with pytest.raises(AssertionError) as exc_info:
        result.expect(**{kwarg: expected})
    assert type(exc_info.value) is AssertionError
    assert str(exc_info.value) == _diff(header, expected, actual)


def test_expect_stderr_mismatch_message_prefix(runner):
    @click.command()
    def cli():
        click.echo("err", err=True)

    result = runner.invoke(cli, [])
    assert result.expect(stderr="err\n") is result
    with pytest.raises(AssertionError) as exc_info:
        result.expect(stderr="nope\n")
    assert str(exc_info.value).startswith(
        "Stderr does not match expected:\n--- expected\n+++ actual"
    )


def test_expect_check_order(runner):
    @click.command()
    @click.pass_context
    def cli(ctx):
        click.echo("out")
        click.echo("err", err=True)
        ctx.exit(4)

    result = runner.invoke(cli, [])

    with pytest.raises(AssertionError) as exc_info:
        result.expect(0, output="x\n", stdout="y\n", stderr="z\n")
    assert str(exc_info.value).startswith("Expected exit code 0, got 4.")

    with pytest.raises(AssertionError) as exc_info:
        result.expect(4, output="x\n", stdout="y\n", stderr="z\n")
    assert str(exc_info.value).startswith("Output does not match expected:\n")

    with pytest.raises(AssertionError) as exc_info:
        result.expect(None, output=result.output, stdout="y\n", stderr="z\n")
    assert str(exc_info.value).startswith("Stdout does not match expected:\n")

    with pytest.raises(AssertionError) as exc_info:
        result.expect(4, stdout="out\n", stderr="z\n")
    assert str(exc_info.value).startswith("Stderr does not match expected:\n")


def test_expect_output_stdout_stderr_are_keyword_only(runner):
    @click.command()
    def cli():
        click.echo("hi")

    result = runner.invoke(cli, [])
    assert result.expect(0, output="hi\n", stdout="hi\n", stderr="") is result
    with pytest.raises(TypeError):
        result.expect(0, "hi\n")
