"""Tests for the MCP server tool functions."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from llmwiki.kb import create_kb_scaffold
from llmwiki.wiki import write_page

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture()
def mcp_kb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a KB and configure registry for MCP tool tests."""
    from llmwiki.config import KBEntry, Registry

    reg_path = tmp_path / "registry.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg_path))

    kb_dir = tmp_path / "kb"
    create_kb_scaffold(kb_dir, "mcp-test", "MCP test KB", ["test"])

    registry = Registry(registry_path=reg_path)
    registry.add(KBEntry(name="mcp-test", path=str(kb_dir), description="MCP test KB"))
    return kb_dir


def _parse(result: str) -> object:
    return json.loads(result)


# ── kb_list ─────────────────────────────────────────────────


def test_kb_list(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import kb_list

    data = _parse(kb_list())
    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["name"] == "mcp-test"


# ── kb_info ─────────────────────────────────────────────────


def test_kb_info(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import kb_info

    data = _parse(kb_info(kb="mcp-test"))
    assert data["name"] == "mcp-test"
    assert data["valid"] is True


# ── search ──────────────────────────────────────────────────


def test_search_bm25(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import search

    # Need 3+ pages for BM25
    for name, body in [
        ("alpha", "Alpha page about caching strategies"),
        ("beta", "Beta page about database indexing"),
        ("gamma", "Gamma page about testing frameworks"),
    ]:
        write_page(
            mcp_kb / "wiki" / "concepts" / f"{name}.md",
            body,
            {"type": "concept", "tags": ["test"], "confidence": 0.7, "title": name.title()},
        )

    data = _parse(search("caching", kb="mcp-test", mode="bm25"))
    assert isinstance(data, list)


def test_search_no_results(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import search

    data = _parse(search("xyznonexistent", kb="mcp-test", mode="bm25"))
    assert data == []


# ── read / write ────────────────────────────────────────────


def test_write_and_read(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import read, write

    result = _parse(
        write(
            page="wiki/concepts/test-page.md",
            content="Test content here",
            title="Test Page",
            confidence=0.8,
            kb="mcp-test",
        )
    )
    assert result["status"] == "ok"

    data = _parse(read(page="wiki/concepts/test-page.md", kb="mcp-test"))
    assert "Test content" in data["content"]
    assert data["metadata"]["confidence"] == 0.8


def test_read_not_found(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import read

    data = _parse(read(page="wiki/nonexistent.md", kb="mcp-test"))
    assert "error" in data


# ── session lifecycle ───────────────────────────────────────


def test_session_start(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import session_start

    data = _parse(session_start(kb="mcp-test"))
    assert data["status"] == "active"
    assert "title" in data


def test_session_observe(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import session_observe, session_start

    session_start(kb="mcp-test")
    data = _parse(session_observe("Test insight", kb="mcp-test"))
    assert data["observation_count"] == 1


def test_session_observe_no_session(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import session_observe

    data = _parse(session_observe("Test", kb="mcp-test"))
    assert "error" in data


def test_session_latest(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import session_latest, session_start

    # No session yet
    data = _parse(session_latest(kb="mcp-test"))
    assert data is None

    # Start and check
    session_start(kb="mcp-test")
    data = _parse(session_latest(kb="mcp-test"))
    assert data["status"] == "active"


def test_session_end(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import session_end, session_observe, session_start

    session_start(kb="mcp-test")
    session_observe("observation 1", kb="mcp-test")
    data = _parse(session_end(summary="Test completed", kb="mcp-test"))
    assert data["status"] == "archived"
    assert data["summary"] == "Test completed"
    assert data["consolidated"] is not None


def test_session_end_no_session(mcp_kb: Path) -> None:
    from llmwiki.mcp_server import session_end

    data = _parse(session_end(kb="mcp-test"))
    assert "error" in data


# ── full lifecycle ──────────────────────────────────────────


def test_mcp_full_lifecycle(mcp_kb: Path) -> None:
    """Full MCP tool workflow: start, search, write, observe, end."""
    from llmwiki.mcp_server import (
        read,
        search,
        session_end,
        session_observe,
        session_start,
        write,
    )

    # Start session
    s = _parse(session_start(kb="mcp-test"))
    assert s["status"] == "active"

    # Search (empty KB)
    results = _parse(search("architecture", kb="mcp-test", mode="bm25"))
    assert results == []

    # Write a page
    w = _parse(
        write(
            page="wiki/concepts/design.md",
            content="Microservices architecture",
            title="Design",
            kb="mcp-test",
        )
    )
    assert w["status"] == "ok"

    # Read it back
    r = _parse(read(page="wiki/concepts/design.md", kb="mcp-test"))
    assert "Microservices" in r["content"]

    # Observe
    o = _parse(session_observe("Documented microservices design", kb="mcp-test"))
    assert o["observation_count"] == 1

    # End session
    e = _parse(session_end(summary="Design documented", kb="mcp-test"))
    assert e["status"] == "archived"
    assert e["consolidated"] is not None
