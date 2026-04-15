"""CLI integration tests for session commands."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003

import pytest
from typer.testing import CliRunner

from llmwiki.cli import app


@pytest.fixture()
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture()
def session_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runner: CliRunner) -> Path:
    """Set up a registered KB for session tests. Returns kb_dir."""
    reg_path = tmp_path / "registry.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg_path))
    kb_dir = tmp_path / "kb"
    result = runner.invoke(app, ["kb", "create", "test-kb", "--path", str(kb_dir)])
    assert result.exit_code == 0
    return kb_dir


# ── session start ───────────────────────────────────────────


def test_session_start(runner: CliRunner, session_env: Path) -> None:
    result = runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "Session active" in result.output or "Resumed" in result.output
    assert (session_env / "sessions" / "latest.md").exists()


def test_session_start_idempotent(runner: CliRunner, session_env: Path) -> None:
    runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    result = runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "active" in result.output.lower() or "resumed" in result.output.lower()


# ── session latest ──────────────────────────────────────────


def test_session_latest_no_session(runner: CliRunner, session_env: Path) -> None:
    result = runner.invoke(app, ["session", "latest", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "No active session" in result.output


def test_session_latest_shows_info(runner: CliRunner, session_env: Path) -> None:
    runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    result = runner.invoke(app, ["session", "latest", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "Session" in result.output
    assert "active" in result.output.lower()


# ── session observe ─────────────────────────────────────────


def test_session_observe(runner: CliRunner, session_env: Path) -> None:
    runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    result = runner.invoke(app, ["session", "observe", "Redis is fast", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "Recorded" in result.output


def test_session_observe_no_session(runner: CliRunner, session_env: Path) -> None:
    result = runner.invoke(app, ["session", "observe", "orphan", "--kb", "test-kb"])
    assert result.exit_code == 1
    assert "No active session" in result.output


def test_session_observe_shows_count(runner: CliRunner, session_env: Path) -> None:
    runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    runner.invoke(app, ["session", "observe", "First", "--kb", "test-kb"])
    result = runner.invoke(app, ["session", "observe", "Second", "--kb", "test-kb"])
    assert "2 total" in result.output


# ── session end ─────────────────────────────────────────────


def test_session_end(runner: CliRunner, session_env: Path) -> None:
    runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    result = runner.invoke(app, ["session", "end", "--summary", "Done", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "archived" in result.output.lower()
    assert not (session_env / "sessions" / "latest.md").exists()


def test_session_end_no_session(runner: CliRunner, session_env: Path) -> None:
    result = runner.invoke(app, ["session", "end", "--kb", "test-kb"])
    assert result.exit_code == 1
    assert "No active session" in result.output


def test_session_end_consolidates(runner: CliRunner, session_env: Path) -> None:
    runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    runner.invoke(app, ["session", "observe", "Caching is important", "--kb", "test-kb"])
    result = runner.invoke(app, ["session", "end", "--summary", "Learned stuff", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "Consolidated" in result.output


def test_session_end_no_consolidation_without_observations(
    runner: CliRunner, session_env: Path
) -> None:
    runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    result = runner.invoke(app, ["session", "end", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "No observations" in result.output


# ── session list ────────────────────────────────────────────


def test_session_list_empty(runner: CliRunner, session_env: Path) -> None:
    result = runner.invoke(app, ["session", "list", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "No archived sessions" in result.output


def test_session_list_after_end(runner: CliRunner, session_env: Path) -> None:
    runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    runner.invoke(app, ["session", "end", "--summary", "First session", "--kb", "test-kb"])
    result = runner.invoke(app, ["session", "list", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "Session" in result.output


# ── full lifecycle via CLI ──────────────────────────────────


def test_cli_session_lifecycle(runner: CliRunner, session_env: Path) -> None:
    """Start → observe → observe → end → list → verify."""
    # Start
    r = runner.invoke(app, ["session", "start", "--kb", "test-kb"])
    assert r.exit_code == 0

    # Observe
    r = runner.invoke(app, ["session", "observe", "Redis config found", "--kb", "test-kb"])
    assert r.exit_code == 0

    r = runner.invoke(app, ["session", "observe", "JWT auth detected", "--kb", "test-kb"])
    assert r.exit_code == 0

    # Latest shows observations
    r = runner.invoke(app, ["session", "latest", "--kb", "test-kb"])
    assert r.exit_code == 0
    assert "2" in r.output  # observation count

    # End
    r = runner.invoke(app, ["session", "end", "--summary", "Explored auth", "--kb", "test-kb"])
    assert r.exit_code == 0
    assert "Consolidated" in r.output

    # Latest shows no session
    r = runner.invoke(app, ["session", "latest", "--kb", "test-kb"])
    assert "No active session" in r.output

    # List shows archived
    r = runner.invoke(app, ["session", "list", "--kb", "test-kb"])
    assert r.exit_code == 0
    assert "Session" in r.output
