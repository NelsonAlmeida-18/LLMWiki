"""Hardened tests for cli.py — untested branches, error paths, stdin."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003

import pytest
from typer.testing import CliRunner

from llmwiki.cli import app
from llmwiki.wiki import read_page, write_page


@pytest.fixture()
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture()
def cli_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Set up a registered KB environment. Returns (kb_path, registry_path)."""
    reg_path = tmp_path / "registry.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg_path))
    kb_dir = tmp_path / "kb"
    result = CliRunner().invoke(app, ["kb", "create", "test-kb", "--path", str(kb_dir)])
    assert result.exit_code == 0, result.output
    return kb_dir, reg_path


# ── kb create ───────────────────────────────────────────────


def test_kb_create_with_tags(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = tmp_path / "reg.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    result = runner.invoke(
        app, ["kb", "create", "tagged", "--path", str(tmp_path / "kb"), "--tags", "a,b,c"]
    )
    assert result.exit_code == 0
    assert "tagged" in result.output


def test_kb_create_with_desc(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = tmp_path / "reg.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    result = runner.invoke(
        app,
        ["kb", "create", "desc-kb", "--path", str(tmp_path / "kb"), "--desc", "A description"],
    )
    assert result.exit_code == 0


def test_kb_create_existing_nonempty_fails(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = tmp_path / "reg.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    (kb_dir / "blocker.txt").write_text("existing")
    result = runner.invoke(app, ["kb", "create", "fail", "--path", str(kb_dir)])
    assert result.exit_code != 0


# ── kb delete ───────────────────────────────────────────────


def test_kb_delete_nonexistent(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = tmp_path / "reg.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    result = runner.invoke(app, ["kb", "delete", "ghost"])
    assert result.exit_code == 1


# ── kb list ─────────────────────────────────────────────────


def test_kb_list_empty(runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reg = tmp_path / "reg.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    result = runner.invoke(app, ["kb", "list"])
    assert result.exit_code == 0
    assert "No knowledge bases" in result.output


def test_kb_list_shows_entries(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    result = runner.invoke(app, ["kb", "list"])
    assert result.exit_code == 0
    assert "test-kb" in result.output


# ── kb link error paths ────────────────────────────────────


def test_kb_link_no_kbs(runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """link with no KBs registered should fail."""
    reg = tmp_path / "reg.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    result = runner.invoke(app, ["kb", "link", "--workspace", str(tmp_path)])
    assert result.exit_code == 1
    assert "No knowledge bases" in result.output


def test_kb_link_with_named_kb(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    kb_dir, _ = cli_env
    result = runner.invoke(app, ["kb", "link", "--kb", "test-kb", "--workspace", str(kb_dir)])
    assert result.exit_code == 0
    assert "Linked" in result.output


def test_kb_link_named_not_found(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    kb_dir, _ = cli_env
    result = runner.invoke(app, ["kb", "link", "--kb", "nonexistent", "--workspace", str(kb_dir)])
    assert result.exit_code == 1


# ── kb info ─────────────────────────────────────────────────


def test_kb_info_with_name(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    result = runner.invoke(app, ["kb", "info", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "test-kb" in result.output


def test_kb_info_no_match(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = tmp_path / "reg.yaml"
    monkeypatch.setenv("LLMWIKI_REGISTRY_PATH", str(reg))
    result = runner.invoke(app, ["kb", "info"])
    assert result.exit_code == 1


# ── write command ───────────────────────────────────────────


def test_write_new_page(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    kb_dir, _ = cli_env
    result = runner.invoke(
        app,
        [
            "write",
            "wiki/concepts/caching.md",
            "--content",
            "# Caching",
            "--title",
            "Caching",
            "--kb",
            "test-kb",
        ],
    )
    assert result.exit_code == 0
    assert "Wrote" in result.output
    assert (kb_dir / "wiki" / "concepts" / "caching.md").exists()


def test_write_stdin(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    """The --stdin flag should read content from stdin."""
    result = runner.invoke(
        app,
        [
            "write",
            "wiki/concepts/stdin-test.md",
            "--stdin",
            "--title",
            "Stdin Test",
            "--kb",
            "test-kb",
        ],
        input="# Content from stdin\nBody text",
    )
    assert result.exit_code == 0
    assert "Wrote" in result.output


def test_write_metadata_only_update(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    """Writing with no --content and no --stdin should preserve existing content."""
    kb_dir, _ = cli_env
    # First create a page
    runner.invoke(
        app,
        [
            "write",
            "wiki/concepts/keep.md",
            "--content",
            "Original body",
            "--title",
            "Keep",
            "--kb",
            "test-kb",
        ],
    )
    # Update metadata only (no --content, no --stdin)
    result = runner.invoke(
        app,
        [
            "write",
            "wiki/concepts/keep.md",
            "--tags",
            "updated",
            "--confidence",
            "0.9",
            "--kb",
            "test-kb",
        ],
    )
    assert result.exit_code == 0
    post = read_page(kb_dir / "wiki" / "concepts" / "keep.md")
    assert post.content == "Original body"


def test_write_updates_log_and_index(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    kb_dir, _ = cli_env
    runner.invoke(
        app,
        [
            "write",
            "wiki/concepts/logged.md",
            "--content",
            "# Logged",
            "--kb",
            "test-kb",
        ],
    )
    log = (kb_dir / "log.md").read_text()
    assert "write wiki/concepts/logged.md" in log
    idx = (kb_dir / "wiki" / "index.md").read_text()
    assert "logged" in idx.lower()


# ── read command ────────────────────────────────────────────


def test_read_existing_page(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    kb_dir, _ = cli_env
    write_page(
        kb_dir / "wiki" / "concepts" / "test.md",
        "My content",
        {"title": "Test", "type": "concept"},
    )
    result = runner.invoke(app, ["read", "wiki/concepts/test.md", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "My content" in result.output


def test_read_missing_page(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    result = runner.invoke(app, ["read", "wiki/concepts/ghost.md", "--kb", "test-kb"])
    assert result.exit_code == 1
    assert "not found" in result.output.lower()


def test_read_meta_only(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    kb_dir, _ = cli_env
    write_page(
        kb_dir / "wiki" / "concepts" / "meta.md",
        "Body",
        {"title": "Meta", "type": "concept", "confidence": 0.7},
    )
    result = runner.invoke(app, ["read", "wiki/concepts/meta.md", "--meta", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "title" in result.output
    assert "Meta" in result.output


# ── ingest command ──────────────────────────────────────────


def test_ingest_basic(runner: CliRunner, cli_env: tuple[Path, Path], tmp_path: Path) -> None:
    src = tmp_path / "source.md"
    src.write_text("---\ntitle: Source\n---\n# Content\nBody")
    result = runner.invoke(app, ["ingest", str(src), "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "Ingested" in result.output


def test_ingest_missing_source(runner: CliRunner, cli_env: tuple[Path, Path]) -> None:
    result = runner.invoke(app, ["ingest", "/tmp/nonexistent.md", "--kb", "test-kb"])
    assert result.exit_code == 1
    assert "not found" in result.output.lower()


def test_ingest_no_copy_flag(runner: CliRunner, cli_env: tuple[Path, Path], tmp_path: Path) -> None:
    kb_dir, _ = cli_env
    src = tmp_path / "source.md"
    src.write_text("---\ntitle: Source\n---\n# Content")
    result = runner.invoke(app, ["ingest", str(src), "--no-copy", "--kb", "test-kb"])
    assert result.exit_code == 0
    assert not (kb_dir / "raw" / "articles" / "source.md").exists()


def test_ingest_shows_contradictions(
    runner: CliRunner, cli_env: tuple[Path, Path], tmp_path: Path
) -> None:
    kb_dir, _ = cli_env
    # Pre-create a conflicting page
    write_page(
        kb_dir / "wiki" / "entities" / "python.md",
        "# Python",
        {"title": "Python", "type": "entity", "confidence": 0.9},
    )
    src = tmp_path / "source.md"
    src.write_text("---\ntitle: Source\nentities:\n  - Python\n---\n# Content\nAbout Python.")
    result = runner.invoke(app, ["ingest", str(src), "--kb", "test-kb"])
    assert result.exit_code == 0
    assert "Contradiction" in result.output or "Skipped" in result.output
