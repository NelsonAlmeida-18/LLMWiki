"""Tests for session.py — lifecycle, archiving, observations, consolidation."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003

import frontmatter

from llmwiki.kb import create_kb_scaffold
from llmwiki.session import (
    SessionInfo,
    add_observation,
    consolidate_session,
    end_session,
    get_latest,
    list_archived,
    read_session,
    start_session,
)

# ── start_session ───────────────────────────────────────────


def test_start_creates_latest(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    info = start_session(kb)

    assert info.status == "active"
    assert info.path == kb / "sessions" / "latest.md"
    assert info.path.exists()
    assert "Session" in info.title


def test_start_idempotent(tmp_path: Path) -> None:
    """Starting twice returns the same session."""
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    first = start_session(kb)
    second = start_session(kb)

    assert first.title == second.title
    assert first.started == second.started


def test_start_creates_frontmatter(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    info = start_session(kb)

    post = frontmatter.load(str(info.path))
    assert post.metadata["status"] == "active"
    assert post.metadata["type"] == "session"
    assert isinstance(post.metadata["observations"], list)
    assert len(post.metadata["observations"]) == 0


def test_start_body_has_heading(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    info = start_session(kb)

    post = frontmatter.load(str(info.path))
    assert "# Session" in post.content
    assert "## Observations" in post.content


# ── end_session ─────────────────────────────────────────────


def test_end_archives(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    info = end_session(kb, summary="Done for the day")

    assert info.status == "archived"
    assert not (kb / "sessions" / "latest.md").exists()
    assert info.path.parent.name == "archive"
    assert info.path.exists()


def test_end_sets_summary(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    info = end_session(kb, summary="Explored caching patterns")

    assert info.summary == "Explored caching patterns"
    post = frontmatter.load(str(info.path))
    assert post.metadata["summary"] == "Explored caching patterns"
    assert "## Summary" in post.content
    assert "Explored caching patterns" in post.content


def test_end_no_summary(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    info = end_session(kb)

    assert info.summary == ""
    post = frontmatter.load(str(info.path))
    assert "## Summary" not in post.content


def test_end_sets_metadata(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    info = end_session(kb, summary="Done")

    post = frontmatter.load(str(info.path))
    assert post.metadata["status"] == "archived"
    assert "ended" in post.metadata
    assert post.metadata["ended"]  # non-empty


def test_end_without_start_raises(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    import pytest

    with pytest.raises(FileNotFoundError, match="No active session"):
        end_session(kb)


# ── get_latest ──────────────────────────────────────────────


def test_get_latest_returns_none_when_no_session(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    assert get_latest(kb) is None


def test_get_latest_returns_active(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    started = start_session(kb)
    latest = get_latest(kb)

    assert latest is not None
    assert latest.title == started.title
    assert latest.status == "active"


def test_get_latest_none_after_end(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    end_session(kb)

    assert get_latest(kb) is None


# ── add_observation ─────────────────────────────────────────


def test_add_observation(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)

    info = add_observation(kb, "Redis is used for caching")
    assert len(info.observations) == 1
    assert "Redis is used for caching" in info.observations


def test_add_multiple_observations(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)

    add_observation(kb, "First observation")
    add_observation(kb, "Second observation")
    info = add_observation(kb, "Third observation")

    assert len(info.observations) == 3


def test_observation_in_body(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    add_observation(kb, "Found a bug in auth")

    post = frontmatter.load(str(kb / "sessions" / "latest.md"))
    assert "Found a bug in auth" in post.content


def test_observation_without_session_raises(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    import pytest

    with pytest.raises(FileNotFoundError, match="No active session"):
        add_observation(kb, "orphan observation")


# ── list_archived ───────────────────────────────────────────


def test_list_archived_empty(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    assert list_archived(kb) == []


def test_list_archived_after_end(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    end_session(kb, summary="Session 1")

    archived = list_archived(kb)
    assert len(archived) == 1
    assert archived[0].status == "archived"


def test_list_archived_multiple(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    # Session 1
    start_session(kb)
    end_session(kb, summary="First")

    # Session 2
    start_session(kb)
    end_session(kb, summary="Second")

    archived = list_archived(kb)
    assert len(archived) == 2


# ── read_session ────────────────────────────────────────────


def test_read_session_returns_info(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    started = start_session(kb)

    info = read_session(started.path)
    assert isinstance(info, SessionInfo)
    assert info.status == "active"


# ── consolidate_session ─────────────────────────────────────


def test_consolidate_creates_wiki_page(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    add_observation(kb, "Redis runs on port 6379")
    add_observation(kb, "Caching reduces DB load")
    info = end_session(kb, summary="Learned about caching")

    page = consolidate_session(kb, info)
    assert page is not None
    assert page.exists()
    assert page.parent.name == "sources"

    post = frontmatter.load(str(page))
    assert post.metadata["type"] == "source"
    assert "session" in post.metadata["tags"]
    assert "episodic" in post.metadata["tags"]
    assert "Redis runs on port 6379" in post.content
    assert "Caching reduces DB load" in post.content
    assert "Learned about caching" in post.content


def test_consolidate_no_observations_returns_none(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    info = end_session(kb)

    page = consolidate_session(kb, info)
    assert page is None


def test_consolidate_without_summary(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    add_observation(kb, "Something interesting")
    info = end_session(kb)

    page = consolidate_session(kb, info)
    assert page is not None
    post = frontmatter.load(str(page))
    assert "## Summary" not in post.content


# ── end-to-end lifecycle ────────────────────────────────────


def test_full_lifecycle(tmp_path: Path) -> None:
    """Start → observe → observe → end → consolidate → verify archived."""
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    # Start
    info = start_session(kb)
    assert info.status == "active"

    # Observe
    add_observation(kb, "Found Redis config")
    add_observation(kb, "Auth uses JWT tokens")

    # Verify latest
    latest = get_latest(kb)
    assert latest is not None
    assert len(latest.observations) == 2

    # End
    ended = end_session(kb, summary="Explored auth and caching")
    assert ended.status == "archived"
    assert get_latest(kb) is None

    # Consolidate
    page = consolidate_session(kb, ended)
    assert page is not None
    assert page.exists()

    # Verify archive
    archived = list_archived(kb)
    assert len(archived) == 1
    assert archived[0].summary == "Explored auth and caching"


def test_observations_preserved_through_archive(tmp_path: Path) -> None:
    """Observations survive the archive move."""
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    start_session(kb)
    add_observation(kb, "Important finding")
    info = end_session(kb)

    assert "Important finding" in info.observations
    post = frontmatter.load(str(info.path))
    assert "Important finding" in post.metadata["observations"]
