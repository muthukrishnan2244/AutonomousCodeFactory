import pytest

import click


def _make_group():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["rm"])
    def remove():
        """Remove an item."""
        click.echo("removed")

    @cli.command()
    def add():
        """Add an item."""
        click.echo("added")

    return cli


@pytest.mark.parametrize(
    ("aliases", "expected"),
    [
        (["rm", "del"], ("rm", "del")),
        (("del", "rm"), ("del", "rm")),
        (iter(["x"]), ("x",)),
        ([], ()),
        (None, ()),
    ],
)
def test_aliases_stored_as_tuple_in_order(aliases, expected):
    cmd = click.Command("remove", aliases=aliases)
    assert cmd.aliases == expected
    assert isinstance(cmd.aliases, tuple)


def test_aliases_default_empty_tuple_including_group():
    assert click.Command("remove").aliases == ()
    assert click.Group("cli").aliases == ()
    grp = click.Group("cli", aliases=["c"])
    assert grp.aliases == ("c",)

    @click.command(aliases=["x", "y"])
    def foo():
        pass

    assert foo.aliases == ("x", "y")


def test_to_info_dict_contains_aliases():
    cmd = click.Command("remove", aliases=["rm", "del"])
    info = cmd.to_info_dict(click.Context(cmd))
    assert info["aliases"] == ["rm", "del"]
    assert isinstance(info["aliases"], list)

    plain = click.Command("add")
    assert plain.to_info_dict(click.Context(plain))["aliases"] == []

    cli = _make_group()
    group_info = cli.to_info_dict(click.Context(cli))
    assert group_info["aliases"] == []
    assert group_info["commands"]["remove"]["aliases"] == ["rm"]
    assert group_info["commands"]["add"]["aliases"] == []


@pytest.mark.parametrize(
    ("aliases", "bad"),
    [
        (["rm", "rm"], "rm"),
        (["remove"], "remove"),
        (["rm", "remove"], "remove"),
        (["rm", "x", "x", "rm"], "x"),
        (["a", "b", "remove", "a"], "remove"),
    ],
)
def test_init_rejects_duplicate_aliases(aliases, bad):
    with pytest.raises(ValueError) as exc_info:
        click.Command("remove", aliases=aliases)

    assert str(exc_info.value) == (
        f"Alias {bad!r} duplicates the name or another alias of command 'remove'."
    )


def test_invoke_through_alias(runner):
    cli = _make_group()
    result = runner.invoke(cli, ["rm"])
    assert result.exit_code == 0
    assert result.output == "removed\n"

    result = runner.invoke(cli, ["remove"])
    assert result.exit_code == 0
    assert result.output == "removed\n"

    ctx = click.Context(cli)
    assert cli.get_command(ctx, "rm") is cli.get_command(ctx, "remove")
    assert cli.get_command(ctx, "rm") is not None
    assert cli.get_command(ctx, "r") is None

    result = runner.invoke(cli, ["r"])
    assert result.exit_code == 2


def test_aliases_are_not_command_names():
    cli = _make_group()
    ctx = click.Context(cli)
    assert cli.list_commands(ctx) == ["add", "remove"]
    assert "rm" not in cli.commands
    assert sorted(cli.commands) == ["add", "remove"]


@pytest.mark.parametrize(
    ("args", "rest"), [(["rm"], []), (["rm", "x", "--y"], ["x", "--y"])]
)
def test_resolve_command_reports_primary_name(args, rest):
    cli = _make_group()
    ctx = click.Context(cli)
    name, cmd, remaining = cli.resolve_command(ctx, args)
    assert name == "remove"
    assert cmd is cli.commands["remove"]
    assert remaining == rest


def test_invoked_subcommand_and_usage_use_primary_name(runner):
    @click.group()
    @click.pass_context
    def cli(ctx):
        click.echo(f"sub={ctx.invoked_subcommand}")

    @cli.command(aliases=["rm"])
    def remove():
        click.echo("removed")

    result = runner.invoke(cli, ["rm"])
    assert result.exit_code == 0
    assert result.output == "sub=remove\nremoved\n"

    result = runner.invoke(cli, ["rm", "--help"])
    assert result.exit_code == 0
    assert "Usage: cli remove [OPTIONS]" in result.output
    assert "Usage: cli rm" not in result.output


def test_help_lists_aliases_and_aligns_columns(runner):
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["rm", "del"])
    def remove():
        """Remove an item."""

    @cli.command()
    def add():
        """Add an item."""

    @cli.command(hidden=True, aliases=["zzq"])
    def hiddencmd():
        """Secret."""

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert "  remove (rm, del)  Remove an item." in lines
    assert "  add" + " " * 15 + "Add an item." in lines
    assert "zzq" not in result.output
    assert "hiddencmd" not in result.output
    assert "Secret" not in result.output


def test_help_single_alias_row(runner):
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["rm"])
    def remove():
        """Remove an item."""

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "  remove (rm)  Remove an item." in result.output.splitlines()


@pytest.mark.parametrize(
    ("existing_aliases", "new_aliases", "bad"),
    [
        ([], ["pull"], "pull"),
        (["pl"], ["pl"], "pl"),
        (["pl"], ["ok", "pull", "pl"], "pull"),
        (["pl"], ["ok", "pl", "pull"], "pl"),
    ],
)
def test_add_command_rejects_alias_conflict(existing_aliases, new_aliases, bad):
    cli = click.Group("cli")
    cli.add_command(click.Command("pull", aliases=existing_aliases))
    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("push", aliases=new_aliases))

    assert str(exc_info.value) == (
        f"Alias {bad!r} for command 'push' conflicts with existing command 'pull'."
    )
    assert list(cli.commands) == ["pull"]


def test_add_command_rejects_name_conflicting_with_alias():
    cli = _make_group()
    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("rm"))
    assert str(exc_info.value) == (
        "Command name 'rm' conflicts with an alias of command 'remove'."
    )

    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("foo"), name="rm")
    assert str(exc_info.value) == (
        "Command name 'rm' conflicts with an alias of command 'remove'."
    )

    # Name check runs before alias checks.
    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("rm", aliases=["add", "remove"]))
    assert str(exc_info.value) == (
        "Command name 'rm' conflicts with an alias of command 'remove'."
    )


def test_failed_add_leaves_group_unchanged():
    cli = _make_group()
    remove_cmd = cli.commands["remove"]
    add_cmd = cli.commands["add"]
    ctx = click.Context(cli)

    with pytest.raises(ValueError):
        cli.add_command(click.Command("push", aliases=["new", "rm"]))
    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("remove", aliases=["x", "add"]))
    assert str(exc_info.value) == (
        "Alias 'add' for command 'remove' conflicts with existing command 'add'."
    )

    assert cli.commands == {"remove": remove_cmd, "add": add_cmd}
    assert cli.list_commands(ctx) == ["add", "remove"]
    assert cli.get_command(ctx, "rm") is remove_cmd
    assert cli.get_command(ctx, "new") is None
    assert cli.get_command(ctx, "x") is None
    assert cli.get_command(ctx, "push") is None
    assert remove_cmd.aliases == ("rm",)


def test_readd_and_replace():
    cli = _make_group()
    ctx = click.Context(cli)
    old = cli.commands["remove"]

    # Re-adding the same object under the same name succeeds.
    cli.add_command(old)
    assert cli.get_command(ctx, "rm") is old

    # Replacement may reuse the replaced command's aliases.
    new = click.Command("remove", aliases=["rm", "del"])
    cli.add_command(new)
    assert cli.commands["remove"] is new
    assert cli.get_command(ctx, "rm") is new
    assert cli.get_command(ctx, "del") is new

    # Old aliases stop resolving after replacement.
    newer = click.Command("remove", aliases=["x"])
    cli.add_command(newer)
    assert cli.get_command(ctx, "rm") is None
    assert cli.get_command(ctx, "del") is None
    assert cli.get_command(ctx, "x") is newer
    assert cli.list_commands(ctx) == ["add", "remove"]

    # The freed alias may now be used by a new command name.
    cli.add_command(click.Command("rm"))
    assert cli.list_commands(ctx) == ["add", "remove", "rm"]


def test_nested_group_with_aliases(runner):
    @click.group()
    def cli():
        pass

    @cli.group(aliases=["g"])
    @click.pass_context
    def grp(ctx):
        click.echo(f"grp:{ctx.invoked_subcommand}")

    @grp.command(aliases=["s"])
    def sub():
        click.echo("sub ran")

    result = runner.invoke(cli, ["g", "s"])
    assert result.exit_code == 0
    assert result.output == "grp:sub\nsub ran\n"

    result = runner.invoke(cli, ["grp", "s"])
    assert result.exit_code == 0
    assert result.output == "grp:sub\nsub ran\n"

    result = runner.invoke(cli, ["g", "s", "--help"])
    assert result.exit_code == 0
    assert "Usage: cli grp sub [OPTIONS]" in result.output

    result = runner.invoke(cli, ["--help"])
    assert "  grp (g)" in result.output
    assert cli.list_commands(click.Context(cli)) == ["grp"]
