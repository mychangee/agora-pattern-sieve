from __future__ import annotations

import dataclasses
from pathlib import Path

import typer.main
from typer.testing import CliRunner

from pattern_sieve.cli import app
from pattern_sieve.ui_coverage import REQUEST_SPECS


def _click_command_map():
    root = typer.main.get_command(app)
    result = {}

    def walk(command, prefix=""):
        if prefix:
            result[prefix] = {param.name: param for param in command.params}
        if hasattr(command, "commands"):
            for name, sub in command.commands.items():
                walk(sub, f"{prefix} {name}".strip())

    walk(root)
    return result


def test_help_works_for_all_commands():
    runner = CliRunner()
    commands = _click_command_map()
    for path in commands:
        if path in ("models", "triage"):
            continue
        proc = runner.invoke(app, [*path.split(), "--help"])
        assert proc.exit_code == 0, f"{path}: {proc.output}"


def _same_default(field_default, click_param):
    default = click_param.default
    if field_default is dataclasses.MISSING:
        return bool(click_param.required) or default in (None, ())
    if isinstance(field_default, Path):
        return str(default) == str(field_default)
    if field_default is None:
        return default in (None, "")
    if isinstance(field_default, bool):
        return default is field_default or default == field_default
    return default == field_default


def test_service_defaults_match_cli_defaults():
    click = _click_command_map()
    mismatches = []
    for command, cls in REQUEST_SPECS.items():
        params = click.get(command)
        if params is None:
            mismatches.append(f"missing click command {command}")
            continue
        for field in dataclasses.fields(cls):
            if field.metadata.get("cli") is None:
                continue
            param = params.get(field.name)
            if param is None:
                mismatches.append(f"{command}: no CLI param for {field.name}")
                continue
            if not _same_default(field.default, param):
                mismatches.append(
                    f"{command}.{field.name}: service={field.default!r} click={param.default!r}"
                )
    assert mismatches == []
