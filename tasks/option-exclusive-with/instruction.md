# Mutually exclusive options via Option(exclusive_with=[...])

Add support for mutually exclusive options to Click. A new `exclusive_with` parameter on `click.Option` lists the parameter names of other options on the same command that must not be supplied together with it. If a user supplies two such options in one invocation, Click raises a `UsageError` that names both options. CLI authors then no longer have to write this check by hand in callbacks.

## API

- `click.Option.__init__(..., exclusive_with: Iterable[str] = (), ...)` is a new keyword argument. It is also accepted through the `@click.option(...)` decorator.
  - Each value is a parameter **name**, meaning the Python identifier such as `"yaml"`, not an option string such as `"--yaml"`.
  - The value is stored on the option as the attribute `exclusive_with`, as a `tuple` of `str`. The default is `()`.
- `Option.to_info_dict()` gains the key `"exclusive_with"`. Its value is a `list` of the names, for example `['yaml']`.

No new top-level exports are added. `click.Option` and `click.option` are already public.

## Behavior

1. Storage:
   - `Option(['--json'], is_flag=True, exclusive_with=['yaml']).exclusive_with == ('yaml',)`
   - `Option(['--x']).exclusive_with == ()`
   - `to_info_dict()["exclusive_with"]` is a list, for example `['yaml']`.

2. **Symmetric relation.** The relation only needs to be declared on one side. Consider a command with `@click.option('--json', is_flag=True, exclusive_with=['yaml'])` and `@click.option('--yaml', is_flag=True)`:
   - Invoking with `['--json', '--yaml']` fails with exit code 2.
   - Invoking with `['--yaml', '--json']` also fails with exit code 2.
   - In both cases the output contains `Error: '--json' cannot be used together with '--yaml'.`
   - The error is a `click.UsageError`.
   - The option declared first on the command is named first, whatever the order on the command line.

3. **Option naming in the message.** Each option is formatted the same way as `Parameter.get_error_hint`: all of its opts, each quoted with single quotes, joined with ` / `. For example, with `@click.option('-j', '--json', is_flag=True, exclusive_with=['out'])` and `@click.option('-o', '--out')`, the args `['-j', '-o', 'f']` produce output containing `Error: '-j' / '--json' cannot be used together with '-o' / '--out'.`

   The general message format is `<A> cannot be used together with <B>.`, where `<A>` is the earlier-declared option.

4. **What counts as supplied.** An option counts as supplied only if its `ParameterSource` is `COMMANDLINE` or `ENVIRONMENT`. Values from `DEFAULT`, `DEFAULT_MAP` or `PROMPT` never trigger a conflict. Take `--json` (flag) declared exclusive with `--fmt`:
   - If `--fmt` has `default='text'`, then `['--json']` succeeds, and the callback receives `json=True, fmt='text'`.
   - If `--fmt` has `envvar='FMT'` and the environment is `{'FMT': 'csv'}`, then `['--json']` fails with exit code 2. The output contains `Error: '--json' cannot be used together with '--fmt'.`

5. **Boolean flag pairs.** Explicitly passing the secondary flag still counts as supplying the option. With `@click.option('--color/--no-color', exclusive_with=['plain'])` and `@click.option('--plain', is_flag=True)`, the args `['--no-color', '--plain']` fail. The output contains `Error: '--color' / '--no-color' cannot be used together with '--plain'.`

6. **Three or more options.** Only one error is raised, for the first conflicting pair. To find that pair:
   - Take the earliest-declared supplied option that has a supplied conflicting partner.
   - Pair it with its earliest-declared supplied partner.
   - Partners include options it lists and options that list it.

   Example: flags `--a` (`exclusive_with=['b', 'c']`), `--b` and `--c`, declared in that order. The args `['--c', '--b', '--a']` produce output containing `Error: '--a' cannot be used together with '--b'.` Supplying only one of them, or none, succeeds.

7. **Timing.** The check runs after all parameters have been processed, so eager options are not blocked:
   - With an exclusive pair present, `['--json', '--yaml', '--help']` prints help and exits with code 0.
   - Under `resilient_parsing=True` no conflict error is raised. For example, `cmd.make_context('cmd', ['--json', '--yaml'], resilient_parsing=True)` succeeds.

8. **Unknown names.** Naming a parameter that does not exist on the command raises `TypeError` when the command is created. This includes creation through decorators. The message must match exactly. For example, `click.Command('cmd', params=[click.Option(['--json'], is_flag=True, exclusive_with=['yml'])])` raises `TypeError` with the message `Option 'json' is declared exclusive with unknown parameter 'yml'.` The general format is `Option '<option name>' is declared exclusive with unknown parameter '<missing name>'.`

All error texts above are exact. For usage errors, the program output must **contain** the quoted `Error: ...` line. For the `TypeError`, `str(exc)` must **equal** the quoted message.

## Constraints

- Keep all existing behavior unchanged, and keep the existing test suite passing.
- Do not add any new dependencies.
- Edit only files under `src/click/`.
