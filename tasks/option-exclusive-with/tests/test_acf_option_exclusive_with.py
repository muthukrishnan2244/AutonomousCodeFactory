import pytest

import click


def _json_yaml_cmd():
    @click.command()
    @click.option("--json", is_flag=True, exclusive_with=["yaml"])
    @click.option("--yaml", is_flag=True)
    def cmd(json, yaml):
        click.echo(f"json={json} yaml={yaml}")

    return cmd


def test_exclusive_with_stored_as_tuple():
    opt = click.Option(["--json"], is_flag=True, exclusive_with=["yaml"])
    assert opt.exclusive_with == ("yaml",)
    assert isinstance(opt.exclusive_with, tuple)

    multi = click.Option(["--a"], is_flag=True, exclusive_with=iter(["b", "c"]))
    assert multi.exclusive_with == ("b", "c")


def test_exclusive_with_default_is_empty_tuple():
    opt = click.Option(["--x"])
    assert opt.exclusive_with == ()


def test_to_info_dict_contains_exclusive_with_list():
    opt = click.Option(["--json"], is_flag=True, exclusive_with=("yaml",))
    info = opt.to_info_dict()
    assert info["exclusive_with"] == ["yaml"]
    assert isinstance(info["exclusive_with"], list)


@pytest.mark.parametrize(
    "args", [["--json", "--yaml"], ["--yaml", "--json"]], ids=["decl", "reversed"]
)
def test_conflict_is_symmetric_and_names_first_declared(runner, args):
    cmd = _json_yaml_cmd()
    result = runner.invoke(cmd, args)
    assert result.exit_code == 2
    assert "Error: '--json' cannot be used together with '--yaml'." in result.output
    assert "json=" not in result.output


def test_conflict_declared_on_later_option_names_earlier_first(runner):
    @click.command()
    @click.option("--yaml", is_flag=True)
    @click.option("--json", is_flag=True, exclusive_with=["yaml"])
    def cmd(yaml, json):
        click.echo("ran")

    result = runner.invoke(cmd, ["--json", "--yaml"])
    assert result.exit_code == 2
    assert "Error: '--yaml' cannot be used together with '--json'." in result.output
    assert "ran" not in result.output


def test_conflict_raises_usage_error(runner):
    cmd = _json_yaml_cmd()
    result = runner.invoke(cmd, ["--yaml", "--json"], standalone_mode=False)
    assert isinstance(result.exception, click.UsageError)
    assert (
        result.exception.format_message()
        == "'--json' cannot be used together with '--yaml'."
    )


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], "json=False yaml=False\n"),
        (["--json"], "json=True yaml=False\n"),
        (["--yaml"], "json=False yaml=True\n"),
    ],
)
def test_single_or_no_option_succeeds(runner, args, expected):
    cmd = _json_yaml_cmd()
    result = runner.invoke(cmd, args)
    assert result.exit_code == 0, result.output
    assert result.output == expected


def test_error_names_all_opts_like_error_hint(runner):
    @click.command()
    @click.option("-j", "--json", is_flag=True, exclusive_with=["out"])
    @click.option("-o", "--out")
    def cmd(json, out):
        click.echo("ran")

    result = runner.invoke(cmd, ["-j", "-o", "f"])
    assert result.exit_code == 2
    assert (
        "Error: '-j' / '--json' cannot be used together with '-o' / '--out'."
        in result.output
    )


def test_default_value_does_not_conflict(runner):
    @click.command()
    @click.option("--json", is_flag=True, exclusive_with=["fmt"])
    @click.option("--fmt", default="text")
    def cmd(json, fmt):
        click.echo(f"json={json!r} fmt={fmt!r}")

    result = runner.invoke(cmd, ["--json"])
    assert result.exit_code == 0, result.output
    assert result.output == "json=True fmt='text'\n"


def test_default_map_and_prompt_do_not_conflict(runner):
    @click.command()
    @click.option("--json", is_flag=True, exclusive_with=["fmt", "name"])
    @click.option("--fmt")
    @click.option("--name", prompt=True)
    def cmd(json, fmt, name):
        click.echo(f"json={json!r} fmt={fmt!r} name={name!r}")

    result = runner.invoke(
        cmd, ["--json"], default_map={"fmt": "csv"}, input="bob\n"
    )
    assert result.exit_code == 0, result.output
    assert "json=True fmt='csv' name='bob'" in result.output


def test_environment_value_conflicts(runner):
    @click.command()
    @click.option("--json", is_flag=True, exclusive_with=["fmt"])
    @click.option("--fmt", envvar="FMT")
    def cmd(json, fmt):
        click.echo("ran")

    result = runner.invoke(cmd, ["--json"], env={"FMT": "csv"})
    assert result.exit_code == 2
    assert "Error: '--json' cannot be used together with '--fmt'." in result.output
    assert "ran" not in result.output

    ok = runner.invoke(cmd, [], env={"FMT": "csv"})
    assert ok.exit_code == 0, ok.output


@pytest.mark.parametrize("flag", ["--no-color", "--color"])
def test_boolean_flag_pair_counts_as_supplied(runner, flag):
    @click.command()
    @click.option("--color/--no-color", exclusive_with=["plain"])
    @click.option("--plain", is_flag=True)
    def cmd(color, plain):
        click.echo("ran")

    result = runner.invoke(cmd, [flag, "--plain"])
    assert result.exit_code == 2
    assert (
        "Error: '--color' / '--no-color' cannot be used together with '--plain'."
        in result.output
    )


def _abc_cmd():
    @click.command()
    @click.option("--a", is_flag=True, exclusive_with=["b", "c"])
    @click.option("--b", is_flag=True)
    @click.option("--c", is_flag=True)
    def cmd(a, b, c):
        click.echo(f"a={a} b={b} c={c}")

    return cmd


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--c", "--b", "--a"], "Error: '--a' cannot be used together with '--b'."),
        (["--a", "--b", "--c"], "Error: '--a' cannot be used together with '--b'."),
        (["--c", "--a"], "Error: '--a' cannot be used together with '--c'."),
        (["--b", "--a"], "Error: '--a' cannot be used together with '--b'."),
    ],
)
def test_three_options_reports_first_conflicting_pair(runner, args, expected):
    result = runner.invoke(_abc_cmd(), args)
    assert result.exit_code == 2
    assert expected in result.output
    assert result.output.count("cannot be used together with") == 1


@pytest.mark.parametrize(
    "args", [[], ["--a"], ["--b"], ["--c"], ["--b", "--c"]]
)
def test_three_options_non_conflicting_succeed(runner, args):
    result = runner.invoke(_abc_cmd(), args)
    assert result.exit_code == 0, result.output
    assert result.output.startswith("a=")


def test_eager_help_and_resilient_parsing_not_blocked(runner):
    cmd = _json_yaml_cmd()
    result = runner.invoke(cmd, ["--json", "--yaml", "--help"])
    assert result.exit_code == 0
    assert "Usage:" in result.output
    assert "cannot be used together" not in result.output

    ctx = cmd.make_context("cmd", ["--json", "--yaml"], resilient_parsing=True)
    assert ctx.params["json"] is True
    assert ctx.params["yaml"] is True

    with pytest.raises(click.UsageError):
        cmd.make_context("cmd", ["--json", "--yaml"])


def test_unknown_name_raises_type_error():
    with pytest.raises(TypeError) as exc_info:
        click.Command(
            "cmd",
            params=[click.Option(["--json"], is_flag=True, exclusive_with=["yml"])],
        )
    assert (
        str(exc_info.value)
        == "Option 'json' is declared exclusive with unknown parameter 'yml'."
    )

    with pytest.raises(TypeError) as exc_info:

        @click.command()
        @click.option("--out-file", exclusive_with=["yaml", "missing"])
        @click.option("--yaml", is_flag=True)
        def cmd(out_file, yaml):
            pass

    assert (
        str(exc_info.value)
        == "Option 'out_file' is declared exclusive with unknown parameter 'missing'."
    )

    # Valid names (including the option string form being wrong) are distinguished.
    with pytest.raises(TypeError) as exc_info:
        click.Command(
            "cmd",
            params=[
                click.Option(["--json"], is_flag=True, exclusive_with=["--yaml"]),
                click.Option(["--yaml"], is_flag=True),
            ],
        )
    assert (
        str(exc_info.value)
        == "Option 'json' is declared exclusive with unknown parameter '--yaml'."
    )
