from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import typer.main

from pattern_sieve.cli import app
from pattern_sieve.ui_coverage import coverage_rows

STATIC = Path(__file__).resolve().parents[1] / "src" / "pattern_sieve" / "static"
AUTO_IGNORED = {"install_completion", "show_completion"}


def _canonical(value: str) -> str:
    return value.lstrip("-").replace("-", "_")


def _click_options():
    cmd = typer.main.get_command(app)
    found: dict[str, set[str]] = {}

    def walk(command, prefix: str):
        names: set[str] = set()
        for param in command.params:
            if param.name in AUTO_IGNORED:
                continue
            names.add(param.name)
            for opt in getattr(param, "opts", []) or []:
                if str(opt).startswith("--"):
                    names.add(_canonical(str(opt)))
        if prefix:
            found[prefix] = names
        if hasattr(command, "commands"):
            for name, sub in command.commands.items():
                walk(sub, f"{prefix} {name}".strip())

    walk(cmd, "")
    # top-level --version row is represented as --version in coverage
    return found


def test_cli_options_are_covered_by_matrix():
    rows = [row for row in coverage_rows() if not row.get("startup_only") and not row.get("api_only")]
    matrix: dict[str, set[str]] = {}
    for row in rows:
        command = row["command"]
        if command == "--version":
            command = "--version"
        matrix.setdefault(command, set()).add(row["option"])
    click = _click_options()
    # app version row
    matrix.setdefault("--version", {"version"})
    click["--version"] = {"version"}
    missing: list[str] = []
    click.pop("triage serve", None)
    for command, options in click.items():
        have = matrix.get(command, set())
        for option in sorted(options):
            if option not in have:
                # allow matrix alias action/action_id or file variants
                aliases = {option}
                if option == "action_id":
                    aliases.add("action")
                if option == "action":
                    aliases.add("action_id")
                if not (aliases & have):
                    missing.append(f"{command} --{option}")
    assert missing == []
    for command, options in matrix.items():
        click_options = click.get(command, set())
        for option in sorted(options):
            aliases = {option}
            if option == "action_id":
                aliases.add("action")
            if option == "action":
                aliases.add("action_id")
            if not (aliases & click_options):
                missing.append(f"ghost matrix row {command} {option}")
    assert missing == []


def test_static_pages_and_option_markers():
    rows = [row for row in coverage_rows() if not row.get("startup_only")]
    pages = {row["ui_page"] for row in rows if row["ui_page"] != "startup"}
    for page in pages:
        path = STATIC / "pages" / f"{page}.js"
        assert path.is_file(), f"missing page {page}"
    assert (STATIC / "index.html").is_file()
    assert (STATIC / "app.js").is_file()
    for row in rows:
        page = row["ui_page"]
        if page == "startup":
            continue
        text = (STATIC / "pages" / f"{page}.js").read_text(encoding="utf-8")
        if page in ("review", "sort"):
            text += "\n" + (STATIC / "pages" / "review-core.js").read_text(encoding="utf-8")
        command = row["command"]
        if row.get("api_only"):
            continue
        if command == "--version":
            continue
        if row.get("behavior_note") == "ui_uses_served_root":
            continue
        assert f'data-cli-command="{command}"' in text, f"missing command marker {command} on {page}"
        option = row["option"]
        if row.get("behavior_note") == "ui_preview_without_root":
            option = "print_config"
        aliases = {option, option.replace("_", "-")}
        if option == "action_id":
            aliases.add("action")
        markers = set(re.findall(r'data-cli-option="([^"]+)"', text))
        canonical_markers = {_canonical(marker) for marker in markers} | markers
        if "-o" in markers:
            canonical_markers.add("out")
        assert aliases & (canonical_markers | markers), f"missing option marker {option} for {command} on {page}"


def test_static_js_syntax_with_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    files = sorted(STATIC.rglob("*.js"))
    assert files
    for path in files:
        proc = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
        assert proc.returncode == 0, f"{path}: {proc.stderr}"


def test_static_js_helper_unit_tests_with_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    test_file = Path(__file__).resolve().parent / "static_js" / "t13_helpers.test.mjs"
    proc = subprocess.run([node, "--test", str(test_file)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_t16_review_sort_page_markers_and_no_mode():
    review = (STATIC / "pages" / "review.js").read_text(encoding="utf-8")
    sort = (STATIC / "pages" / "sort.js").read_text(encoding="utf-8")
    core = (STATIC / "pages" / "review-core.js").read_text(encoding="utf-8")
    assert 'data-cli-command="triage label"' in review
    assert 'data-cli-command="triage conflicts"' in review
    assert 'data-cli-command="triage move"' in sort
    assert 'data-cli-command="triage undo"' in sort
    assert "data-move" not in review and "label_and_move" not in review
    assert "data-act" not in sort
    assert "data-cli-command" not in core
    assert "label_and_move" not in core
