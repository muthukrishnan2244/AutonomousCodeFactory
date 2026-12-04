import datetime
from datetime import timedelta

import pytest

import click


def _fail_message(dtype, value):
    with pytest.raises(click.BadParameter) as exc_info:
        dtype.convert(value, None, None)
    return exc_info.value.message


def test_duration_is_exported_param_type():
    assert issubclass(click.Duration, click.ParamType)
    assert click.Duration is click.types.Duration
    assert click.Duration().name == "duration"

    if hasattr(click, "__all__"):
        assert "Duration" in click.__all__


@pytest.mark.parametrize(
    ("value", "expect"),
    [
        ("1h30m", timedelta(hours=1, minutes=30)),
        ("90s", timedelta(seconds=90)),
        ("2d", timedelta(days=2)),
        ("1w", timedelta(weeks=1)),
        ("1w2d", timedelta(days=9)),
        ("250ms", timedelta(milliseconds=250)),
        ("1H30M", timedelta(hours=1, minutes=30)),
        ("2D", timedelta(days=2)),
        ("250MS", timedelta(milliseconds=250)),
        ("30m1h", timedelta(hours=1, minutes=30)),
        ("1w1d1h1m1s1ms", timedelta(1, 1, 0, 1, 1, 1, 1)),
        ("1m500ms", timedelta(minutes=1, milliseconds=500)),
        ("500ms1m", timedelta(minutes=1, milliseconds=500)),
    ],
)
def test_duration_converts_unit_components(value, expect):
    assert click.Duration().convert(value, None, None) == expect


@pytest.mark.parametrize(
    ("value", "expect"),
    [
        ("1.5h", timedelta(minutes=90)),
        ("0.5d", timedelta(hours=12)),
        ("0s", timedelta(0)),
        ("10m", timedelta(minutes=10)),
    ],
)
def test_duration_accepts_integer_and_decimal_numbers(value, expect):
    assert click.Duration().convert(value, None, None) == expect


@pytest.mark.parametrize(
    ("value", "expect"),
    [
        (" 10m ", timedelta(minutes=10)),
        ("\t1h30m\n", timedelta(hours=1, minutes=30)),
        ("  45  ", timedelta(seconds=45)),
    ],
)
def test_duration_strips_surrounding_whitespace(value, expect):
    assert click.Duration().convert(value, None, None) == expect


@pytest.mark.parametrize(
    ("value", "expect"),
    [
        ("45", timedelta(seconds=45)),
        ("0", timedelta(0)),
        ("1.5", timedelta(seconds=1.5)),
    ],
)
def test_duration_bare_number_means_seconds(value, expect):
    assert click.Duration().convert(value, None, None) == expect


def test_duration_timedelta_passthrough_returns_same_object():
    td = timedelta(minutes=7, seconds=3)
    result = click.Duration().convert(td, None, None)
    assert result is td


@pytest.mark.parametrize(
    ("value", "unit"),
    [
        ("5x", "x"),
        ("2y", "y"),
        ("1h5x", "x"),
    ],
)
def test_duration_unknown_unit_message(value, unit):
    message = _fail_message(click.Duration(), value)
    assert message == (
        f"'{value}' is not a valid duration: unknown unit '{unit}'."
        " Valid units: w, d, h, m, s, ms."
    )


def test_duration_unknown_unit_option_exit_code_and_output(runner):
    @click.command()
    @click.option("--timeout", type=click.Duration())
    def cli(timeout):
        click.echo(repr(timeout))

    result = runner.invoke(cli, ["--timeout", "5x"])
    assert result.exit_code == 2
    assert (
        "Invalid value for '--timeout': '5x' is not a valid duration:"
        " unknown unit 'x'. Valid units: w, d, h, m, s, ms."
    ) in result.output


@pytest.mark.parametrize(
    "value",
    ["", "abc", "1h 30m", "-5m", "h", "ms", "-5", "   "],
)
def test_duration_malformed_input_message(value):
    message = _fail_message(click.Duration(), value)
    assert message == f"'{value}' is not a valid duration."


@pytest.mark.parametrize(
    ("value", "unit"),
    [
        ("1h2h", "h"),
        ("1s2s", "s"),
        ("1ms2ms", "ms"),
        ("1m1h2m", "m"),
    ],
)
def test_duration_repeated_unit_message(value, unit):
    message = _fail_message(click.Duration(), value)
    assert message == (
        f"'{value}' is not a valid duration: unit '{unit}' given more than once."
    )


def test_duration_minimum_bound():
    dtype = click.Duration(min=timedelta(seconds=1))

    assert dtype.convert("1s", None, None) == timedelta(seconds=1)
    assert dtype.convert("1000ms", None, None) == timedelta(seconds=1)
    assert dtype.convert("2s", None, None) == timedelta(seconds=2)

    assert (
        _fail_message(dtype, "500ms")
        == "'500ms' is less than the minimum duration 0:00:01."
    )
    assert (
        _fail_message(dtype, "999ms")
        == "'999ms' is less than the minimum duration 0:00:01."
    )


def test_duration_maximum_bound():
    dtype = click.Duration(max=timedelta(hours=1))

    assert dtype.convert("1h", None, None) == timedelta(hours=1)
    assert dtype.convert("3600s", None, None) == timedelta(hours=1)
    assert dtype.convert("59m", None, None) == timedelta(minutes=59)

    assert (
        _fail_message(dtype, "2h") == "'2h' is greater than the maximum duration 1:00:00."
    )
    assert (
        _fail_message(dtype, "3601s")
        == "'3601s' is greater than the maximum duration 1:00:00."
    )


def test_duration_min_and_max_together(runner):
    @click.command()
    @click.option(
        "--timeout",
        type=click.Duration(min=timedelta(seconds=1), max=timedelta(days=1)),
    )
    def cli(timeout):
        click.echo(timeout.total_seconds())

    result = runner.invoke(cli, ["--timeout", "1d"])
    assert result.exit_code == 0, result.output
    assert result.output == "86400.0\n"

    result = runner.invoke(cli, ["--timeout", "1s"])
    assert result.exit_code == 0, result.output
    assert result.output == "1.0\n"

    result = runner.invoke(cli, ["--timeout", "2d"])
    assert result.exit_code == 2
    assert (
        "Invalid value for '--timeout': '2d' is greater than the maximum"
        " duration 1 day, 0:00:00."
    ) in result.output

    result = runner.invoke(cli, ["--timeout", "0s"])
    assert result.exit_code == 2
    assert "'0s' is less than the minimum duration 0:00:01." in result.output


def test_duration_option_converts_value_and_default(runner):
    @click.command()
    @click.option("--timeout", type=click.Duration(), default="10m")
    def cli(timeout):
        assert isinstance(timeout, datetime.timedelta)
        click.echo(timeout.total_seconds())

    result = runner.invoke(cli, ["--timeout", "1h30m"])
    assert result.exit_code == 0, result.output
    assert result.output == "5400.0\n"

    result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "600.0\n"


def test_duration_metavar_and_repr(runner):
    @click.command()
    @click.option("--timeout", type=click.Duration(), help="How long.")
    @click.argument("interval", type=click.Duration())
    def cli(timeout, interval):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "--timeout DURATION" in result.output
    assert "Usage: cli [OPTIONS] DURATION" in result.output

    ctx = click.Context(cli)
    dtype = click.Duration()
    option = click.Option(["--timeout"], type=dtype)
    argument = click.Argument(["interval"], type=dtype)
    assert dtype.get_metavar(option, ctx) == "DURATION"
    assert dtype.get_metavar(argument, ctx) == "DURATION"

    assert repr(click.Duration()) == "DURATION"
    assert repr(click.Duration(min=timedelta(seconds=1))) == "DURATION"


def test_duration_to_info_dict():
    assert click.Duration().to_info_dict() == {
        "param_type": "Duration",
        "name": "duration",
        "min": None,
        "max": None,
    }

    lo = timedelta(seconds=1)
    hi = timedelta(hours=2)
    assert click.Duration(min=lo, max=hi).to_info_dict() == {
        "param_type": "Duration",
        "name": "duration",
        "min": lo,
        "max": hi,
    }

    info_dict_type = click.types.DurationInfoDict
    assert set(info_dict_type.__annotations__) >= {"param_type", "name", "min", "max"}
