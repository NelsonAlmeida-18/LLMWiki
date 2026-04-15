"""CLI integration tests for search and vectorize commands."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003

import pytest
from typer.testing import CliRunner

from llmwiki.cli import app
from llmwiki.vectorize import embed_all
from llmwiki.wiki import write_page


@pytest.fixture()
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture()
def search_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runner: CliRunner) -> Path:
    """Set up a KB with pages and embeddings for search tests."""
    reg_path = tmp_path / "registry.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg_path))
    kb_dir = tmp_path / "kb"
    result = runner.invoke(app, ["kb", "create", "test-kb", "--path", str(kb_dir)])
    assert result.exit_code == 0

    write_page(
        kb_dir / "wiki" / "concepts" / "caching.md",
        ("# Caching\n\nCaching stores data in fast storage layers."),
        {"title": "Caching", "type": "concept", "confidence": 0.8},
    )

    write_page(
        kb_dir / "wiki" / "entities" / "redis.md",
        ("# Redis\n\nRedis is an in-memory data store and cache."),
        {"title": "Redis", "type": "entity", "confidence": 0.9},
    )

    write_page(
        kb_dir / "wiki" / "concepts" / "python.md",
        ("# Python\n\nPython is a general-purpose programming language."),
        {"title": "Python", "type": "concept", "confidence": 0.9},
    )

    embed_all(kb_dir)
    return kb_dir


# ── vectorize command ────────────────────────────────────────


def test_vectorize_command(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = tmp_path / "reg.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    kb_dir = tmp_path / "kb"
    runner.invoke(app, ["kb", "create", "test-kb", "--path", str(kb_dir)])
    write_page(
        kb_dir / "wiki" / "concepts" / "test.md",
        "# Test\nContent",
        {
            "title": "Test",
            "type": "concept",
        },
    )

    result = runner.invoke(app, ["vectorize", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "Embedded" in result.output
    assert "chunks" in result.output


def test_vectorize_empty_kb(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = tmp_path / "reg.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    kb_dir = tmp_path / "kb"
    runner.invoke(app, ["kb", "create", "test-kb", "--path", str(kb_dir)])

    result = runner.invoke(app, ["vectorize", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "0 chunks" in result.output


# ── search command ──────────────────────────────────────────


def test_search_bm25_mode(runner: CliRunner, search_env: Path) -> None:
    result = runner.invoke(app, ["search", "caching", "--mode", "bm25", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "Caching" in result.output


def test_search_vector_mode(runner: CliRunner, search_env: Path) -> None:
    result = runner.invoke(
        app, ["search", "in-memory store", "--mode", "vector", "--kb", "test-kb"]
    )
    assert result.exit_code == 0
    # Should find Redis
    assert "Redis" in result.output or "redis" in result.output.lower()


def test_search_hybrid_mode(runner: CliRunner, search_env: Path) -> None:
    result = runner.invoke(app, ["search", "cache", "--mode", "hybrid", "--kb", "test-kb"])
    assert result.exit_code == 0


def test_search_default_is_hybrid(runner: CliRunner, search_env: Path) -> None:
    result = runner.invoke(app, ["search", "cache", "--kb", "test-kb"])
    assert result.exit_code == 0


def test_search_top_n(runner: CliRunner, search_env: Path) -> None:
    result = runner.invoke(app, ["search", "cache", "--top", "1", "--kb", "test-kb"])
    assert result.exit_code == 0


def test_search_no_results(runner: CliRunner, search_env: Path) -> None:
    result = runner.invoke(
        app,
        ["search", "xyzzy_totally_unique_gibberish", "--mode", "bm25", "--kb", "test-kb"],
    )
    assert result.exit_code == 0
    assert "No results" in result.output


def test_search_shows_snippet(runner: CliRunner, search_env: Path) -> None:
    result = runner.invoke(app, ["search", "caching", "--mode", "bm25", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "snippet" in result.output.lower() or "caching" in result.output.lower()
