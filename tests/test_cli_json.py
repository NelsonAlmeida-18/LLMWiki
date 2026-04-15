"""Tests for --format=json output on all CLI commands."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from typer.testing import CliRunner

from llmwiki.cli import app
from llmwiki.wiki import write_page

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture()
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture()
def json_kb(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runner: CliRunner,
) -> Path:
    """Create and register a KB for JSON output tests."""
    reg = tmp_path / "registry.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    kb_dir = tmp_path / "kb"
    result = runner.invoke(app, ["kb", "create", "json-test", "--path", str(kb_dir)])
    assert result.exit_code == 0, result.output
    return kb_dir


# ── kb list ─────────────────────────────────────────────────


def test_kb_list_json(json_kb: Path, runner: CliRunner) -> None:
    result = runner.invoke(app, ["kb", "list", "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["name"] == "json-test"
    assert "path" in data[0]
    assert "tags" in data[0]


def test_kb_list_json_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runner: CliRunner
) -> None:
    reg = tmp_path / "registry.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    result = runner.invoke(app, ["kb", "list", "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data == []


# ── kb info ─────────────────────────────────────────────────


def test_kb_info_json(json_kb: Path, runner: CliRunner) -> None:
    result = runner.invoke(app, ["kb", "info", "--kb", "json-test", "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["name"] == "json-test"
    assert data["valid"] is True
    assert data["issues"] == []


# ── read ────────────────────────────────────────────────────


def test_read_json(json_kb: Path, runner: CliRunner) -> None:
    page_path = json_kb / "wiki" / "concepts" / "test.md"
    write_page(page_path, "Hello world", {"type": "concept", "tags": ["test"], "confidence": 0.8})

    result = runner.invoke(
        app, ["read", "wiki/concepts/test.md", "--kb", "json-test", "--format", "json"]
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "content" in data
    assert "Hello world" in data["content"]
    assert data["metadata"]["type"] == "concept"
    assert data["metadata"]["confidence"] == 0.8


def test_read_json_not_found(json_kb: Path, runner: CliRunner) -> None:
    result = runner.invoke(
        app, ["read", "wiki/nonexistent.md", "--kb", "json-test", "--format", "json"]
    )
    assert result.exit_code == 1


# ── search ──────────────────────────────────────────────────


def test_search_json_bm25(json_kb: Path, runner: CliRunner) -> None:
    # Write a few pages to make BM25 work (needs 3+ docs)
    for name, body in [
        ("alpha", "Alpha page about caching strategies"),
        ("beta", "Beta page about database indexing"),
        ("gamma", "Gamma page about testing frameworks"),
    ]:
        write_page(
            json_kb / "wiki" / "concepts" / f"{name}.md",
            body,
            {"type": "concept", "tags": ["test"], "confidence": 0.7, "title": name.title()},
        )

    result = runner.invoke(
        app, ["search", "caching", "--kb", "json-test", "--mode", "bm25", "--format", "json"]
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert isinstance(data, list)
    # Should find at least the alpha page
    if data:
        assert "page_path" in data[0]
        assert "score" in data[0]
        assert "snippet" in data[0]


def test_search_json_no_results(json_kb: Path, runner: CliRunner) -> None:
    result = runner.invoke(
        app, ["search", "xyznonexistent", "--kb", "json-test", "--mode", "bm25", "--format", "json"]
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data == []


# ── session start ───────────────────────────────────────────


def test_session_start_json(json_kb: Path, runner: CliRunner) -> None:
    result = runner.invoke(app, ["session", "start", "--kb", "json-test", "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["status"] == "active"
    assert "title" in data
    assert "started" in data
    assert "path" in data


# ── session observe ─────────────────────────────────────────


def test_session_observe_json(json_kb: Path, runner: CliRunner) -> None:
    runner.invoke(app, ["session", "start", "--kb", "json-test"])
    result = runner.invoke(
        app,
        ["session", "observe", "Test observation", "--kb", "json-test", "--format", "json"],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["observation_count"] == 1


# ── session latest ──────────────────────────────────────────


def test_session_latest_json(json_kb: Path, runner: CliRunner) -> None:
    runner.invoke(app, ["session", "start", "--kb", "json-test"])
    result = runner.invoke(app, ["session", "latest", "--kb", "json-test", "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["status"] == "active"


def test_session_latest_json_no_session(json_kb: Path, runner: CliRunner) -> None:
    result = runner.invoke(app, ["session", "latest", "--kb", "json-test", "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data is None


# ── session end ─────────────────────────────────────────────


def test_session_end_json(json_kb: Path, runner: CliRunner) -> None:
    runner.invoke(app, ["session", "start", "--kb", "json-test"])
    runner.invoke(app, ["session", "observe", "obs1", "--kb", "json-test"])
    result = runner.invoke(
        app,
        ["session", "end", "--summary", "Test session", "--kb", "json-test", "--format", "json"],
    )
    assert result.exit_code == 0
    # Strip any non-JSON prefix (e.g. HuggingFace warnings from embed_page)
    raw = result.output
    json_start = raw.index("{")
    data = json.loads(raw[json_start:])
    assert data["status"] == "archived"
    assert data["summary"] == "Test session"
    assert data["consolidated"] is not None
    assert "session" in data["consolidated"]


def test_session_end_json_no_session(json_kb: Path, runner: CliRunner) -> None:
    result = runner.invoke(app, ["session", "end", "--kb", "json-test", "--format", "json"])
    assert result.exit_code == 1


# ── session list ────────────────────────────────────────────


def test_session_list_json_empty(json_kb: Path, runner: CliRunner) -> None:
    result = runner.invoke(app, ["session", "list", "--kb", "json-test", "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data == []


def test_session_list_json_after_archive(json_kb: Path, runner: CliRunner) -> None:
    runner.invoke(app, ["session", "start", "--kb", "json-test"])
    runner.invoke(app, ["session", "observe", "obs1", "--kb", "json-test"])
    runner.invoke(app, ["session", "end", "--summary", "Done", "--kb", "json-test"])
    result = runner.invoke(app, ["session", "list", "--kb", "json-test", "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert len(data) == 1
    assert data[0]["status"] == "archived"


# ── Full lifecycle (e2e) ────────────────────────────────────


def test_copilot_e2e_workflow(json_kb: Path, runner: CliRunner) -> None:
    """Simulate a full Copilot workflow: start session, search, write, observe, end."""
    # 1. Start session
    result = runner.invoke(app, ["session", "start", "--kb", "json-test", "--format", "json"])
    assert result.exit_code == 0
    session = json.loads(result.output)
    assert session["status"] == "active"

    # 2. Search (should return empty for fresh KB via BM25)
    result = runner.invoke(
        app, ["search", "architecture", "--kb", "json-test", "--mode", "bm25", "--format", "json"]
    )
    assert result.exit_code == 0
    results = json.loads(result.output)
    assert isinstance(results, list)

    # 3. Write a page
    result = runner.invoke(
        app,
        [
            "write",
            "wiki/concepts/architecture.md",
            "--kb",
            "json-test",
            "--title",
            "System Architecture",
            "--type",
            "concept",
            "--content",
            "The system uses a three-layer architecture.",
            "--confidence",
            "0.8",
        ],
    )
    assert result.exit_code == 0

    # 4. Read the page back (JSON)
    result = runner.invoke(
        app,
        ["read", "wiki/concepts/architecture.md", "--kb", "json-test", "--format", "json"],
    )
    assert result.exit_code == 0
    page = json.loads(result.output)
    assert "three-layer" in page["content"]
    assert page["metadata"]["confidence"] == 0.8

    # 5. Record observation
    result = runner.invoke(
        app,
        [
            "session",
            "observe",
            "Wrote architecture page with three-layer design",
            "--kb",
            "json-test",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    obs = json.loads(result.output)
    assert obs["observation_count"] == 1

    # 6. End session
    result = runner.invoke(
        app,
        [
            "session",
            "end",
            "--summary",
            "Documented system architecture",
            "--kb",
            "json-test",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    ended = json.loads(result.output)
    assert ended["status"] == "archived"
    assert ended["consolidated"] is not None

    # 7. Verify archived session appears in list
    result = runner.invoke(app, ["session", "list", "--kb", "json-test", "--format", "json"])
    assert result.exit_code == 0
    archives = json.loads(result.output)
    assert len(archives) == 1
