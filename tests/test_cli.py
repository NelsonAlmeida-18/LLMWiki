"""Smoke test: CLI loads and responds."""

from typer.testing import CliRunner

from llmwiki.cli import app

runner = CliRunner()


def test_cli_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "llmwiki" in result.output.lower() or "knowledge" in result.output.lower()
