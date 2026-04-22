"""Tests for Phase 12 — Copilot Re-Integration (checkpoint, supersede, continuous context)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import frontmatter
import pytest

if TYPE_CHECKING:
    from pathlib import Path

    from typer.testing import CliRunner

from llmwiki.cli import app
from llmwiki.session import (
    add_observation,
    checkpoint_session,
    end_session,
    read_session,
    start_session,
)
from llmwiki.wiki import default_frontmatter, read_page, supersede_page, write_page

# ══════════════════════════════════════════════════════════════
# Session checkpoint
# ══════════════════════════════════════════════════════════════


class TestSessionCheckpoint:
    def test_checkpoint_creates_archive(self, kb_scaffold: Path) -> None:
        start_session(kb_scaffold)
        info = checkpoint_session(kb_scaffold, note="mid-task save")
        assert info.status == "active"

        # Verify archive snapshot was created
        archive_dir = kb_scaffold / "sessions" / "archive"
        snapshots = list(archive_dir.glob("*.md"))
        assert len(snapshots) == 1

        # Verify archive is marked as checkpoint
        post = frontmatter.load(str(snapshots[0]))
        assert post.metadata["status"] == "checkpoint"

    def test_checkpoint_preserves_active_session(self, kb_scaffold: Path) -> None:
        start_session(kb_scaffold)
        add_observation(kb_scaffold, "first obs")
        checkpoint_session(kb_scaffold, note="save point 1")

        # Session should still be active
        latest = kb_scaffold / "sessions" / "latest.md"
        assert latest.exists()
        info = read_session(latest)
        assert info.status == "active"

    def test_checkpoint_records_note_as_observation(self, kb_scaffold: Path) -> None:
        start_session(kb_scaffold)
        info = checkpoint_session(kb_scaffold, note="task A complete")
        assert any("[checkpoint]" in obs for obs in info.observations)

    def test_checkpoint_without_note(self, kb_scaffold: Path) -> None:
        start_session(kb_scaffold)
        info = checkpoint_session(kb_scaffold)
        # No crash, no observation added
        assert len(info.observations) == 0

    def test_multiple_checkpoints(self, kb_scaffold: Path) -> None:
        start_session(kb_scaffold)
        add_observation(kb_scaffold, "obs 1")
        checkpoint_session(kb_scaffold, note="cp1")
        add_observation(kb_scaffold, "obs 2")
        checkpoint_session(kb_scaffold, note="cp2")

        archive_dir = kb_scaffold / "sessions" / "archive"
        snapshots = list(archive_dir.glob("*.md"))
        assert len(snapshots) == 2

    def test_checkpoint_then_end(self, kb_scaffold: Path) -> None:
        start_session(kb_scaffold)
        add_observation(kb_scaffold, "important finding")
        checkpoint_session(kb_scaffold, note="midpoint")
        info = end_session(kb_scaffold, summary="done")

        assert info.status == "archived"
        # Should have 3 archives: checkpoint + end
        archive_dir = kb_scaffold / "sessions" / "archive"
        snapshots = list(archive_dir.glob("*.md"))
        assert len(snapshots) == 2  # 1 checkpoint + 1 end

    def test_checkpoint_no_session_raises(self, kb_scaffold: Path) -> None:
        with pytest.raises(FileNotFoundError):
            checkpoint_session(kb_scaffold, note="no session")

    def test_cli_checkpoint_text(self, registered_kb: Path, runner: CliRunner) -> None:
        runner.invoke(app, ["session", "start", "--kb", "test-kb"])
        result = runner.invoke(app, ["session", "checkpoint", "--note", "save point", "--kb", "test-kb"])
        assert result.exit_code == 0
        assert "Checkpoint saved" in result.output

    def test_cli_checkpoint_json(self, registered_kb: Path, runner: CliRunner) -> None:
        runner.invoke(app, ["session", "start", "--kb", "test-kb"])
        result = runner.invoke(app, ["session", "checkpoint", "--note", "save", "--kb", "test-kb", "-f", "json"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status"] == "checkpointed"

    def test_cli_checkpoint_no_session(self, registered_kb: Path, runner: CliRunner) -> None:
        result = runner.invoke(app, ["session", "checkpoint", "--kb", "test-kb"])
        assert result.exit_code == 1


# ══════════════════════════════════════════════════════════════
# Page supersession
# ══════════════════════════════════════════════════════════════


class TestSupersedePage:
    def test_supersede_preserves_history(self, kb_scaffold: Path) -> None:
        page_path = kb_scaffold / "wiki" / "concepts" / "choice.md"
        write_page(page_path, "# Choice\n\nOriginal content.\n", default_frontmatter("Choice", confidence=0.5))

        supersede_page(page_path, "# Choice\n\nUpdated content.\n", reason="new evidence")

        post = read_page(page_path)
        assert post.content.strip() == "# Choice\n\nUpdated content."
        supersedes = post.metadata["supersedes"]
        assert len(supersedes) == 1
        assert supersedes[0]["confidence"] == 0.5
        assert supersedes[0]["reason"] == "new evidence"
        assert "content_hash" in supersedes[0]

    def test_supersede_updates_confidence(self, kb_scaffold: Path) -> None:
        page_path = kb_scaffold / "wiki" / "concepts" / "choice.md"
        write_page(page_path, "Old content", default_frontmatter("Choice", confidence=0.3))

        supersede_page(page_path, "New content", new_metadata={"confidence": 0.9}, reason="verified")

        post = read_page(page_path)
        assert post.metadata["confidence"] == 0.9
        assert post.metadata["supersedes"][0]["confidence"] == 0.3

    def test_supersede_chain(self, kb_scaffold: Path) -> None:
        page_path = kb_scaffold / "wiki" / "concepts" / "chain.md"
        write_page(page_path, "v1", default_frontmatter("Chain", confidence=0.3))

        supersede_page(page_path, "v2", new_metadata={"confidence": 0.5}, reason="first update")
        supersede_page(page_path, "v3", new_metadata={"confidence": 0.9}, reason="confirmed")

        post = read_page(page_path)
        assert post.content.strip() == "v3"
        assert len(post.metadata["supersedes"]) == 2
        assert post.metadata["supersedes"][0]["confidence"] == 0.3
        assert post.metadata["supersedes"][1]["confidence"] == 0.5

    def test_supersede_without_reason(self, kb_scaffold: Path) -> None:
        page_path = kb_scaffold / "wiki" / "concepts" / "noreason.md"
        write_page(page_path, "old", default_frontmatter("NoReason"))

        supersede_page(page_path, "new")

        post = read_page(page_path)
        assert "reason" not in post.metadata["supersedes"][0]

    def test_cli_supersede_text(self, registered_kb: Path, runner: CliRunner) -> None:
        # Create a page first
        runner.invoke(app, ["write", "wiki/concepts/test.md", "--content", "original", "--title", "Test", "--kb", "test-kb"])
        result = runner.invoke(app, ["supersede", "wiki/concepts/test.md", "--content", "updated", "--reason", "better info", "--kb", "test-kb"])
        assert result.exit_code == 0
        assert "Superseded" in result.output
        assert "better info" in result.output

    def test_cli_supersede_json(self, registered_kb: Path, runner: CliRunner) -> None:
        runner.invoke(app, ["write", "wiki/concepts/test.md", "--content", "original", "--title", "Test", "--kb", "test-kb"])
        result = runner.invoke(
            app, ["supersede", "wiki/concepts/test.md", "--content", "updated", "--reason", "json test", "--kb", "test-kb", "-f", "json"]
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status"] == "superseded"

    def test_cli_supersede_nonexistent(self, registered_kb: Path, runner: CliRunner) -> None:
        result = runner.invoke(app, ["supersede", "wiki/concepts/nope.md", "--content", "x", "--kb", "test-kb"])
        assert result.exit_code == 1
        assert "not found" in result.output

    def test_cli_supersede_with_confidence(self, registered_kb: Path, runner: CliRunner) -> None:
        runner.invoke(app, ["write", "wiki/concepts/conf.md", "--content", "old", "--title", "Conf", "--confidence", "0.3", "--kb", "test-kb"])
        runner.invoke(app, ["supersede", "wiki/concepts/conf.md", "--content", "new", "--confidence", "0.9", "--kb", "test-kb"])

        result = runner.invoke(app, ["read", "wiki/concepts/conf.md", "--kb", "test-kb", "-f", "json"])
        data = json.loads(result.output)
        assert data["metadata"]["confidence"] == 0.9


# ══════════════════════════════════════════════════════════════
# Continuous context flow (integration)
# ══════════════════════════════════════════════════════════════


class TestContinuousContext:
    def test_observe_checkpoint_observe_end(self, kb_scaffold: Path) -> None:
        """Full lifecycle: start → observe → checkpoint → observe → end."""
        start_session(kb_scaffold)
        add_observation(kb_scaffold, "discovered caching bottleneck")
        checkpoint_session(kb_scaffold, note="identified problem")
        add_observation(kb_scaffold, "added Redis layer")
        info = end_session(kb_scaffold, summary="Fixed caching")

        assert len(info.observations) == 3  # 2 obs + 1 checkpoint note
        archive_dir = kb_scaffold / "sessions" / "archive"
        archives = list(archive_dir.glob("*.md"))
        assert len(archives) == 2  # 1 checkpoint + 1 end

    def test_supersede_then_search_finds_new(self, kb_scaffold: Path) -> None:
        """After superseding, search should find the new content."""
        from llmwiki.search import bm25_search

        page_path = kb_scaffold / "wiki" / "concepts" / "db.md"
        write_page(page_path, "# Database\n\nWe use MySQL.\n", default_frontmatter("Database"))

        results = bm25_search("MySQL", kb_scaffold)
        assert any("MySQL" in r.snippet for r in results)

        supersede_page(page_path, "# Database\n\nWe switched to PostgreSQL.\n", reason="JSONB support")

        results = bm25_search("PostgreSQL", kb_scaffold)
        assert any("PostgreSQL" in r.snippet for r in results)


# ══════════════════════════════════════════════════════════════
# MCP server tools (unit-level)
# ══════════════════════════════════════════════════════════════


class TestMCPPhase12Tools:
    def test_mcp_imports(self) -> None:
        """Verify Phase 12 MCP tools are importable."""
        from llmwiki.mcp_server import (
            detect_cross_contradictions_tool,
            detect_duplicates_tool,
            federated_search_tool,
            session_checkpoint,
            supersede,
        )

        assert callable(session_checkpoint)
        assert callable(supersede)
        assert callable(federated_search_tool)
        assert callable(detect_duplicates_tool)
        assert callable(detect_cross_contradictions_tool)
