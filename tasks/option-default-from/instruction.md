# Option default_from: fall back to another parameter's value

Add a `default_from` argument to `click.Option` so an option can fall back to the final processed value of another parameter in the same command. For example, `--backup-dir` can default to whatever `--output-dir` resolved to. Today this needs a callback with hand-written ordering logic. `default_from` makes the dependency declarative, evaluates parameters in the right order, and shows the dependency in help output.

## API

- `click.Option.__init__` (in `src/click/core.py`) accepts a new keyword argument `default_from: str | None = None`. The `@click.option(...)` decorator forwards it.
- The value is the Python name (`param.name`) of another parameter in the same command, for example `default_from="src"` for `--src`.
- The value is stored as `Option.default_from`.
- No new top-level exports.

## Behavior

1. **Basic fallback.** Take a command with `@click.option('--src', default='a.txt')` and `@click.option('--dst', default_from='src')`:
   - `--src in.txt` gives `dst == 'in.txt'`.
   - No options gives `dst == 'a.txt'`.
   - `--src x --dst y` gives `dst == 'y'`.
2. **Parameter source.** When the fallback supplies the value, `ctx.get_parameter_source('dst')` is `ParameterSource.DEFAULT`. When `--dst` is passed, it is `ParameterSource.COMMANDLINE`.
3. **Precedence.** All of the following take priority over `default_from`, each with its normal `ParameterSource`:
   - an explicit command-line value;
   - an environment variable (e.g. `envvar='DST'`);
   - a `default_map` entry.

   Example: with `default_map={'dst': 'm'}` and `--src x`, the result is `dst == 'm'` and the source is `ParameterSource.DEFAULT_MAP`.
4. **Order independence.** Declaration order does not matter. If `--dst` (with `default_from='src'`) is declared before `--src`, `--src` is still resolved first and `dst` receives its processed value.
5. **Chains.** With `--a`, `--b default_from='a'` and `--c default_from='b'`, invoking with only `--a 5` gives `b == '5'` and `c == '5'`.
6. **Type conversion.**
   - The referenced value is the source parameter's final processed value, after its type conversion and callback. It is then converted by this option's own type.
   - Example: with `@click.option('--port', type=int, default=8080)` and `@click.option('--label', default_from='port', type=str)`, no args gives `label == '8080'`.
7. **`None` source.** If the source resolves to `None` (no default and not given), the dependent option resolves to `None`.
8. **Construction errors.** These are raised when the `Option` is constructed, and the messages must match exactly:
   - If `default` is passed explicitly (any value, including `None`) together with `default_from`, raise `TypeError("'default' and 'default_from' are mutually exclusive.")`.
   - If `default_from` equals the option's own name, raise `TypeError("Option 'dst' cannot use itself as default_from.")`, using the option's name in place of `dst`.
9. **Invocation errors.** These are raised when the command is invoked, during parameter processing. They propagate as `TypeError`; they are not converted to usage errors. The messages must match exactly:
   - **Unknown name.** Raise `TypeError("Option 'dst' has default_from='nope', but the command has no parameter named 'nope'.")`.
   - **Cycle.** For example `--a default_from='b'` and `--b default_from='a'`. Raise `TypeError("Cycle detected in default_from: a -> b -> a")`. The path starts at the first parameter, in declaration order, that is part of the cycle. It follows `default_from` links and ends by repeating that first name.
10. **Help output.**
    - When `show_default` is enabled, either `show_default=True` on the option or `show_default=True` on the context, the help line for `--dst` ends with `[default: (same as --src)]`. It does not show a literal value.
    - The name shown is the source's first long option string (starting with `--`) if it has one, otherwise its first option string. If the source is not an `Option`, its `human_readable_name` is shown.
    - When `show_default` is off, no default text is added.
    - If `show_default` is a string, that string is shown, as in existing behavior.
11. **Info dict.** `Option.to_info_dict()` includes `'default_from': 'src'` for an option declared with `default_from='src'`, and `'default_from': None` otherwise.
12. **Required options.**
    - `required=True` combined with `default_from` is allowed.
    - The option is satisfied whenever the fallback produces a non-missing value.
    - `MissingParameter` is raised for the option only when both the option itself and its source value are missing.

## Constraints

- Keep all existing behavior unchanged, and keep all existing tests passing.
- Add no new dependencies.
- Edit only files under `src/click/`.
