import pytest

import click
from click.core import ParameterSource


def _make_cli(params, seen):
    def callback(**kwargs):
        ctx = click.get_current_context()
        seen.update(kwargs)
        seen["_sources"] = {name: ctx.get_parameter_source(name) for name in kwargs}

    return click.Command("cli", params=params, callback=callback)


def _help_line(output, opt):
    for line in output.splitlines():
        if line.strip().startswith(opt):
            return line.rstrip()
    raise AssertionError(f"no help line for {opt!r} in:\n{output}")


@pytest.mark.parametrize("src_first", [True, False])
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--src", "in.txt"], "in.txt"),
        ([], "a.txt"),
        (["--src", "x", "--dst", "y"], "y"),
        (["--dst", "y"], "y"),
    ],
)
def test_basic_fallback_independent_of_declaration_order(
    runner, args, expected, src_first
):
    seen = {}
    src = click.Option(["--src"], default="a.txt")
    dst = click.Option(["--dst"], default_from="src")
    params = [src, dst] if src_first else [dst, src]
    cli = _make_cli(params, seen)

    result = runner.invoke(cli, args)
    assert result.exception is None, result.output
    assert result.exit_code == 0
    assert seen["dst"] == expected


@pytest.mark.parametrize(
    ("args", "expected_value", "expected_source"),
    [
        ([], "a.txt", ParameterSource.DEFAULT),
        (["--src", "x"], "x", ParameterSource.DEFAULT),
        (["--dst", "y"], "y", ParameterSource.COMMANDLINE),
    ],
)
def test_parameter_source_default_vs_commandline(
    runner, args, expected_value, expected_source
):
    seen = {}

    @click.command()
    @click.option("--src", default="a.txt")
    @click.option("--dst", default_from="src")
    @click.pass_context
    def cli(ctx, src, dst):
        seen["dst"] = dst
        seen["source"] = ctx.get_parameter_source("dst")

    result = runner.invoke(cli, args)
    assert result.exception is None, result.output
    assert seen["dst"] == expected_value
    assert seen["source"] is expected_source


@pytest.mark.parametrize(
    ("args", "env", "default_map", "expected_value", "expected_source"),
    [
        (
            ["--src", "x", "--dst", "c"],
            {"DST": "e"},
            {"dst": "m"},
            "c",
            ParameterSource.COMMANDLINE,
        ),
        (["--src", "x"], {"DST": "e"}, None, "e", ParameterSource.ENVIRONMENT),
        (["--src", "x"], {"DST": "e"}, {"dst": "m"}, "e", ParameterSource.ENVIRONMENT),
        (["--src", "x"], None, {"dst": "m"}, "m", ParameterSource.DEFAULT_MAP),
        ([], None, {"dst": "m"}, "m", ParameterSource.DEFAULT_MAP),
        (["--src", "x"], None, {"src": "q"}, "x", ParameterSource.DEFAULT),
        ([], None, {"src": "q"}, "q", ParameterSource.DEFAULT),
    ],
)
def test_precedence_over_default_from(
    runner, args, env, default_map, expected_value, expected_source
):
    seen = {}

    @click.command()
    @click.option("--src", default="a.txt")
    @click.option("--dst", default_from="src", envvar="DST")
    @click.pass_context
    def cli(ctx, src, dst):
        seen["dst"] = dst
        seen["source"] = ctx.get_parameter_source("dst")

    kwargs = {}
    if default_map is not None:
        kwargs["default_map"] = default_map
    result = runner.invoke(cli, args, env=env or {}, **kwargs)
    assert result.exception is None, result.output
    assert seen["dst"] == expected_value
    assert seen["source"] is expected_source


@pytest.mark.parametrize("order", ["abc", "cba", "bca", "cab"])
def test_chain_of_default_from(runner, order):
    seen = {}
    options = {
        "a": click.Option(["--a"]),
        "b": click.Option(["--b"], default_from="a"),
        "c": click.Option(["--c"], default_from="b"),
    }
    cli = _make_cli([options[name] for name in order], seen)

    result = runner.invoke(cli, ["--a", "5"])
    assert result.exception is None, result.output
    assert seen["a"] == "5"
    assert seen["b"] == "5"
    assert seen["c"] == "5"
    assert seen["_sources"]["b"] is ParameterSource.DEFAULT
    assert seen["_sources"]["c"] is ParameterSource.DEFAULT

    seen.clear()
    result = runner.invoke(cli, ["--a", "5", "--b", "7"])
    assert result.exception is None, result.output
    assert seen["b"] == "7"
    assert seen["c"] == "7"


@pytest.mark.parametrize(
    ("src_kwargs", "dst_type", "args", "expected"),
    [
        ({"type": int, "default": 8080}, str, [], "8080"),
        ({"type": int, "default": 8080}, str, ["--src", "0042"], "42"),
        ({"default": "5"}, int, [], 5),
        ({"type": float, "default": 1.5}, str, [], "1.5"),
    ],
)
def test_type_conversion_of_referenced_value(
    runner, src_kwargs, dst_type, args, expected
):
    seen = {}
    cli = _make_cli(
        [
            click.Option(["--src"], **src_kwargs),
            click.Option(["--dst"], default_from="src", type=dst_type),
        ],
        seen,
    )

    result = runner.invoke(cli, args)
    assert result.exception is None, result.output
    assert seen["dst"] == expected
    assert type(seen["dst"]) is type(expected)


@pytest.mark.parametrize(("args", "expected"), [([], "A.TXT"), (["--src", "q"], "Q")])
def test_referenced_value_is_after_source_callback(runner, args, expected):
    seen = {}

    @click.command()
    @click.option("--dst", default_from="src")
    @click.option(
        "--src", default="a.txt", callback=lambda ctx, param, value: value.upper()
    )
    def cli(dst, src):
        seen["dst"] = dst

    result = runner.invoke(cli, args)
    assert result.exception is None, result.output
    assert seen["dst"] == expected


@pytest.mark.parametrize("dst_type", [str, int])
def test_none_source_gives_none(runner, dst_type):
    seen = {}

    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src", type=dst_type)
    def cli(src, dst):
        seen["src"] = src
        seen["dst"] = dst

    result = runner.invoke(cli, [])
    assert result.exception is None, result.output
    assert result.exit_code == 0
    assert seen["src"] is None
    assert seen["dst"] is None


@pytest.mark.parametrize("default", [None, "x", 0, False, ""])
def test_default_and_default_from_mutually_exclusive(default):
    with pytest.raises(TypeError) as exc_info:
        click.Option(["--dst"], default=default, default_from="src")
    assert str(exc_info.value) == "'default' and 'default_from' are mutually exclusive."

    with pytest.raises(TypeError) as exc_info:
        click.option("--dst", default=default, default_from="src")(lambda dst: None)
    assert str(exc_info.value) == "'default' and 'default_from' are mutually exclusive."


@pytest.mark.parametrize(
    ("decls", "name"),
    [(["--dst"], "dst"), (["-o", "--out-dir"], "out_dir"), (["-x", "thing"], "thing")],
)
def test_self_reference_raises_at_construction(decls, name):
    with pytest.raises(TypeError) as exc_info:
        click.Option(decls, default_from=name)
    assert str(exc_info.value) == f"Option {name!r} cannot use itself as default_from."
    opt = click.Option(decls, default_from="other")
    assert opt.default_from == "other"


@pytest.mark.parametrize("args", [[], ["--src", "x"], ["--dst", "y"]])
def test_unknown_default_from_raises_on_invoke(runner, args):
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="nope")
    def cli(src, dst):
        pass

    with pytest.raises(TypeError) as exc_info:
        runner.invoke(cli, args, catch_exceptions=False)
    assert str(exc_info.value) == (
        "Option 'dst' has default_from='nope', but the command has no parameter"
        " named 'nope'."
    )

    result = runner.invoke(cli, args)
    assert isinstance(result.exception, TypeError)
    assert result.exit_code != 0
    assert not isinstance(result.exception, click.UsageError)


@pytest.mark.parametrize(
    ("specs", "expected"),
    [
        ([("a", "b"), ("b", "a")], "a -> b -> a"),
        ([("b", "a"), ("a", "b")], "b -> a -> b"),
        ([("x", "a"), ("a", "b"), ("b", "c"), ("c", "a")], "a -> b -> c -> a"),
        ([("z", None), ("c", "a"), ("a", "b"), ("b", "c")], "c -> a -> b -> c"),
    ],
)
def test_cycle_detected_on_invoke(runner, specs, expected):
    params = [click.Option([f"--{name}"], default_from=ref) for name, ref in specs]
    cli = click.Command("cli", params=params, callback=lambda **kw: None)

    with pytest.raises(TypeError) as exc_info:
        runner.invoke(cli, [], catch_exceptions=False)
    assert str(exc_info.value) == f"Cycle detected in default_from: {expected}"


@pytest.mark.parametrize(
    ("option_show_default", "ctx_show_default", "expected_end", "absent"),
    [
        (True, None, "[default: (same as --src)]", "a.txt"),
        (None, True, "[default: (same as --src)]", "a.txt"),
        (False, True, None, "[default"),
        (None, None, None, "[default"),
        ("custom", None, "[default: (custom)]", "same as"),
    ],
)
def test_help_output_default_text(
    runner, option_show_default, ctx_show_default, expected_end, absent
):
    context_settings = {}
    if ctx_show_default is not None:
        context_settings["show_default"] = ctx_show_default
    dst_kwargs = {}
    if option_show_default is not None:
        dst_kwargs["show_default"] = option_show_default

    @click.command(context_settings=context_settings)
    @click.option("--src", default="a.txt")
    @click.option("--dst", default_from="src", **dst_kwargs)
    def cli(src, dst):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    line = _help_line(result.output, "--dst")
    if expected_end is not None:
        assert line.endswith(expected_end), line
    assert absent not in line


@pytest.mark.parametrize(
    ("src_decl", "ref", "shown"),
    [
        (["-s"], "s", "-s"),
        (["-s", "--src"], "src", "--src"),
        (["-s", "--src", "--source"], "src", "--src"),
        (["-s", "srcname"], "srcname", "-s"),
        ("argument", "src", "SRC"),
    ],
)
def test_help_display_name_of_source(runner, src_decl, ref, shown):
    if src_decl == "argument":
        src_param = click.Argument(["src"], required=False)
    else:
        src_param = click.Option(src_decl, default="v")
    dst = click.Option(["--dst"], default_from=ref, show_default=True)
    cli = click.Command("cli", params=[src_param, dst], callback=lambda **kw: None)

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    line = _help_line(result.output, "--dst")
    assert line.endswith(f"[default: (same as {shown})]"), line


def test_info_dict_includes_default_from():
    with_ref = click.Option(["--dst"], default_from="src")
    without = click.Option(["--src"], default="a.txt")
    assert with_ref.default_from == "src"
    assert without.default_from is None
    assert with_ref.to_info_dict()["default_from"] == "src"
    assert "default_from" in without.to_info_dict()
    assert without.to_info_dict()["default_from"] is None

    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        pass

    ctx = click.Context(cli)
    info = cli.to_info_dict(ctx)
    by_name = {p["name"]: p for p in info["params"]}
    assert by_name["dst"]["default_from"] == "src"
    assert by_name["src"]["default_from"] is None


def test_info_dict_equality_compatible_with_existing_expectations():
    # Existing info-dict tests compare against dicts without a
    # "default_from" key and must keep passing, while the key must be
    # present (as None) for options without default_from.
    info = click.Option(["--src"], default="a.txt").to_info_dict()
    assert info["default_from"] is None

    legacy = {k: v for k, v in info.items() if k != "default_from"}
    assert "default_from" not in legacy
    assert (info == legacy) is True
    assert (legacy == info) is True
    assert (info != legacy) is False
    assert (legacy != info) is False
    assert (info == dict(info)) is True
    assert (info != dict(info)) is False

    changed = dict(legacy, hidden=not legacy["hidden"])
    assert (info == changed) is False
    assert (info != changed) is True
    changed_full = dict(info, name="other")
    assert (info == changed_full) is False
    assert (info != changed_full) is True

    ref_info = click.Option(["--src"], default_from="x").to_info_dict()
    assert ref_info["default_from"] == "x"
    ref_legacy = {k: v for k, v in ref_info.items() if k != "default_from"}
    assert (ref_info == ref_legacy) is False
    assert (ref_info != ref_legacy) is True
    assert (ref_info == dict(ref_info, default_from="y")) is False

    assert (info == 5) is False
    assert (info != 5) is True
    assert (info == "x") is False
    assert (info != None) is True  # noqa: E711


@pytest.mark.parametrize(
    ("src_default", "args", "expected"),
    [
        (None, [], None),
        (None, ["--src", "v"], "v"),
        ("d", [], "d"),
        (None, ["--dst", "w"], "w"),
    ],
)
def test_required_with_default_from(runner, src_default, args, expected):
    seen = {}
    src_kwargs = {} if src_default is None else {"default": src_default}

    @click.command()
    @click.option("--src", **src_kwargs)
    @click.option("--dst", default_from="src", required=True)
    def cli(src, dst):
        seen["dst"] = dst

    result = runner.invoke(cli, args)
    if expected is None:
        assert result.exit_code == 2
        assert isinstance(result.exception, SystemExit)
        assert "Missing option '--dst'" in result.output
        assert "dst" not in seen
    else:
        assert result.exception is None, result.output
        assert result.exit_code == 0
        assert seen["dst"] == expected
