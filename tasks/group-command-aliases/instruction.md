# Command aliases for Group subcommands

Add an `aliases` parameter to `click.Command` (and so to `@click.command(...)` and `@group.command(...)`) that registers extra names for a command. A `Group` resolves an alias to the same command, shows the aliases in its help output, and rejects any name or alias that clashes with another. This lets users offer short or legacy names (e.g. `rm` for `remove`) without registering duplicate commands that clutter help output and `list_commands`.

## API

- `click.Command.__init__(..., aliases: Iterable[str] | None = None)`: a new keyword parameter, default `None`. It is stored as the attribute `Command.aliases: tuple[str, ...]`. Subclasses such as `click.Group` inherit it.
- `click.command(name=None, cls=None, **attrs)` and `Group.command(...)`: accept `aliases=[...]` and pass it through to the command class.
- `Command.to_info_dict(ctx)`: the returned dict gains the key `"aliases"`.

No new top-level names are exported.

## Behavior

1. `Command('remove', aliases=['rm', 'del']).aliases == ('rm', 'del')`.
   - The value is stored as a tuple in declaration order.
   - A command created without `aliases`, or with `aliases=None`, has `.aliases == ()`.
2. `cmd.to_info_dict(ctx)['aliases']` gives the aliases as a list.
   - For the command above it is `['rm', 'del']`.
   - It is `[]` when no aliases were given.
3. `Command.__init__` raises `ValueError` if an alias equals the command's own name, or if an alias appears more than once in the list.
   - Example: `Command('remove', aliases=['rm', 'rm'])` raises `ValueError("Alias 'rm' duplicates the name or another alias of command 'remove'.")`.
   - The message must match exactly. It uses the first offending alias, checked in declaration order.
4. Invoking through an alias works like invoking through the name.
   - Setup: `@cli.command(aliases=['rm'])` on `def remove(): click.echo('removed')`.
   - `CliRunner().invoke(cli, ['rm'])` exits with code 0 and output `'removed\n'`.
   - `cli.get_command(ctx, 'rm') is cli.get_command(ctx, 'remove')` is `True`.
5. Aliases are not command names.
   - Setup: commands `remove` (aliases `['rm']`) and `add`.
   - `cli.list_commands(ctx) == ['add', 'remove']`.
   - `cli.commands` maps only primary names, so `'rm' not in cli.commands`.
6. Resolving an alias reports the primary name.
   - `Group.resolve_command(ctx, ['rm'])` returns `('remove', <remove command>, [])`.
   - Inside the group callback, `ctx.invoked_subcommand == 'remove'`.
   - The subcommand's usage line reads `Usage: cli remove [OPTIONS]`.
7. Help output lists aliases next to the name.
   - In the group's `--help` "Commands" section, a command with aliases appears as its name, a space, then its aliases comma-separated in parentheses, in declaration order.
   - Example row: `  remove (rm, del)  Remove an item.`
   - The column width accounts for this longer label.
   - Commands without aliases are formatted exactly as before.
   - Hidden commands and their aliases are not listed.
8. An alias may not clash with any existing name in the group.
   - `Group.add_command` raises `ValueError` if any alias of the new command equals the name or an alias of a different command already in the group.
   - Example: with `pull` registered, `cli.add_command(click.Command('push', aliases=['pull']))` raises `ValueError("Alias 'pull' for command 'push' conflicts with existing command 'pull'.")`.
   - The quoted existing command is always the primary name of the command that owns the clashing name or alias.
   - The message must match exactly.
9. A command name may not clash with an existing alias.
   - `Group.add_command` raises `ValueError` if the new command's registration name equals an alias of a different command already in the group.
   - Example: with `remove` registered with alias `rm`, `cli.add_command(click.Command('rm'))` raises `ValueError("Command name 'rm' conflicts with an alias of command 'remove'.")`.
   - The message must match exactly.
10. Order of checks: the name check (item 9) runs before the alias checks (item 8). Aliases are checked in declaration order.
11. When `add_command` raises, the group is left completely unchanged: its commands, aliases, `list_commands` and resolution stay as they were.
12. Replacing and re-adding still work as before.
    - Re-adding the same command object under the same name succeeds.
    - Adding a command under an existing primary name replaces the old command.
    - On replacement, the old command's aliases stop resolving and the new command's aliases are registered.
    - Conflicts are checked as if the replaced command were already removed, so the new command may reuse the replaced command's aliases.
13. Aliases also work when a `Group` is itself declared with aliases and nested inside another group, e.g. `@cli.group(aliases=['g'])`.

## Constraints

- Keep all existing behavior, and all existing tests, passing. Commands without aliases must behave and render exactly as before.
- Add no new dependencies.
- Edit only files under `src/click/`.
