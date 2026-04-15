"""Shared test fixtures for LLMWiki test suite."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003

import pytest
from typer.testing import CliRunner

from llmwiki.cli import app
from llmwiki.config import KBEntry, Registry
from llmwiki.kb import create_kb_scaffold


@pytest.fixture()
def runner() -> CliRunner:
    """Typer CLI test runner."""
    return CliRunner()


@pytest.fixture()
def isolated_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Set LLMWIKI_REGISTRY_PATH to a temp file and return its path.

    Automatically cleaned up after the test — no env var leaks.
    """
    reg_path = tmp_path / "registry.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg_path))
    return reg_path


@pytest.fixture()
def registry(isolated_registry: Path) -> Registry:
    """A Registry backed by a temp file."""
    return Registry(registry_path=isolated_registry)


@pytest.fixture()
def sample_entry() -> KBEntry:
    """A reusable KBEntry for tests."""
    return KBEntry(
        name="test-kb",
        path="/tmp/test-kb",
        description="Test knowledge base",
        tags=["test", "dev"],
    )


@pytest.fixture()
def kb_scaffold(tmp_path: Path) -> Path:
    """Create a fresh KB scaffold and return its path."""
    kb_dir = tmp_path / "kb"
    create_kb_scaffold(kb_dir, "test-kb", "A test KB", ["test"])
    return kb_dir


@pytest.fixture()
def registered_kb(
    tmp_path: Path,
    isolated_registry: Path,
    runner: CliRunner,
) -> Path:
    """Create and register a KB via CLI. Returns the KB directory path."""
    kb_dir = tmp_path / "kb"
    result = runner.invoke(app, ["kb", "create", "test-kb", "--path", str(kb_dir)])
    assert result.exit_code == 0, result.output
    return kb_dir
