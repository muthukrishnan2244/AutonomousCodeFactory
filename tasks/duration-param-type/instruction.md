# click.Duration parameter type for human-readable time spans

Add `click.Duration`, a parameter type that converts compact, human-readable time spans such as `1h30m`, `90s` or `2d` into `datetime.timedelta` objects. It can optionally enforce minimum and maximum bounds. CLI authors often need timeouts, intervals and retention periods, and today they must write their own parsing and error messages for them.

## API

- `click.types.Duration(min: datetime.timedelta | None = None, max: datetime.timedelta | None = None)`
  - A subclass of `click.ParamType`.
  - It must be exported from the top-level package as `click.Duration`. If `click.__all__` is defined, add `"Duration"` to it.
  - Class attribute: `name = "duration"`.
  - It implements `convert(value, param, ctx)`, `get_metavar(param, ctx)`, `to_info_dict()` and `__repr__`.
- `click.types.DurationInfoDict`
  - A `typing.TypedDict` describing the return value of `Duration.to_info_dict()`.
  - Keys: `param_type: str`, `name: str`, `min: datetime.timedelta | None`, `max: datetime.timedelta | None`.

## Behavior

All errors are raised through `self.fail(...)`, which raises `click.BadParameter`. Every message quoted below must match **exactly**. `{value}` is the original input string, before whitespace is stripped.

1. **Units.** The valid unit suffixes are `w` (weeks), `d` (days), `h` (hours), `m` (minutes), `s` (seconds) and `ms` (milliseconds).
   - Units are case-insensitive.
   - A value is one or more `<number><unit>` components written together with nothing between them, in any order.
   - Examples, where `D = Duration()`:
     - `D.convert("1h30m", None, None) == timedelta(hours=1, minutes=30)`
     - `"90s"` → `timedelta(seconds=90)`
     - `"2d"` → `timedelta(days=2)`
     - `"1w2d"` → `timedelta(days=9)`
     - `"250ms"` → `timedelta(milliseconds=250)`
     - `"1H30M"` → `timedelta(hours=1, minutes=30)`
2. **Numbers, whitespace and passthrough.**
   - A component's number may be a non-negative integer or decimal: `"1.5h"` → `timedelta(minutes=90)`.
   - Leading and trailing whitespace is stripped: `" 10m "` → `timedelta(minutes=10)`.
   - A bare number with no unit means seconds: `"45"` → `timedelta(seconds=45)`.
   - A `timedelta` instance passed to `convert` is returned unchanged, as the same object.
3. **Unknown unit.** A component whose unit is not one of the valid units fails with:
   `'{value}' is not a valid duration: unknown unit '{unit}'. Valid units: w, d, h, m, s, ms.`
   - For example, `"5x"` gives `'5x' is not a valid duration: unknown unit 'x'. Valid units: w, d, h, m, s, ms.`
   - Used as an option `--timeout` with `CliRunner`, the input `5x` exits with code 2. The output contains `Invalid value for '--timeout': '5x' is not a valid duration: unknown unit 'x'. Valid units: w, d, h, m, s, ms.`
4. **Malformed input.** Any other unparseable input fails with:
   `'{value}' is not a valid duration.`
   - `""` → `'' is not a valid duration.`
   - `"abc"` → `'abc' is not a valid duration.`
   - `"1h 30m"` (internal whitespace) → `'1h 30m' is not a valid duration.`
   - `"-5m"` → `'-5m' is not a valid duration.`
   - `"h"` → `'h' is not a valid duration.`
5. **Repeated unit.** Giving the same unit more than once fails with:
   `'{value}' is not a valid duration: unit '{unit}' given more than once.`
   - For example, `"1h2h"` gives `'1h2h' is not a valid duration: unit 'h' given more than once.`
   - `m` and `ms` are different units, so `"1m500ms"` is valid and equals `timedelta(minutes=1, milliseconds=500)`.
6. **Bounds.** Bounds are checked after parsing. In both messages the bound is formatted with `str(timedelta)`.
   - With `Duration(min=timedelta(seconds=1))`, `"500ms"` fails with `'500ms' is less than the minimum duration 0:00:01.`
   - With `Duration(max=timedelta(hours=1))`, `"2h"` fails with `'2h' is greater than the maximum duration 1:00:00.`
   - A value equal to either bound is accepted.
7. **Name, metavar and repr.**
   - `Duration().name == "duration"`.
   - `get_metavar` returns `"DURATION"` for both options and arguments, so the help text shows `--timeout DURATION`.
   - `repr(Duration()) == "DURATION"`.
8. **Info dict.** For example:
