"""Tests for kb.py — scaffold creation and validation."""

from pathlib import Path

import pytest

from llmwiki.kb import create_kb_scaffold, validate_kb


def test_create_scaffold(tmp_path: Path) -> None:
    kb_path = tmp_path / "test-kb"
    result = create_kb_scaffold(kb_path, "test-kb", "A test", ["tag1"])

    assert result == kb_path.resolve()
    assert (kb_path / "raw" / "articles").is_dir()
    assert (kb_path / "raw" / "papers").is_dir()
    assert (kb_path / "raw" / "transcripts").is_dir()
    assert (kb_path / "raw" / "assets").is_dir()
    assert (kb_path / "wiki" / "entities").is_dir()
    assert (kb_path / "wiki" / "concepts").is_dir()
    assert (kb_path / "wiki" / "sources").is_dir()
    assert (kb_path / "wiki" / "explorations").is_dir()
    assert (kb_path / "sessions" / "archive").is_dir()
    assert (kb_path / ".vector").is_dir()
    assert (kb_path / ".obsidian").is_dir()

    # Seed files exist
    assert (kb_path / ".schema.md").exists()
    assert (kb_path / "wiki" / "index.md").exists()
    assert (kb_path / "log.md").exists()
    assert (kb_path / ".llmwiki.yaml").exists()

    # .llmwiki.yaml has the right name
    import yaml

    meta = yaml.safe_load((kb_path / ".llmwiki.yaml").read_text())
    assert meta["name"] == "test-kb"
    assert meta["description"] == "A test"
    assert meta["tags"] == ["tag1"]


def test_create_scaffold_existing_nonempty_raises(tmp_path: Path) -> None:
    kb_path = tmp_path / "existing"
    kb_path.mkdir()
    (kb_path / "file.txt").write_text("occupied")

    with pytest.raises(FileExistsError, match="not empty"):
        create_kb_scaffold(kb_path, "existing")


def test_create_scaffold_empty_dir_ok(tmp_path: Path) -> None:
    kb_path = tmp_path / "empty"
    kb_path.mkdir()
    # Empty dir is fine
    create_kb_scaffold(kb_path, "empty")
    assert (kb_path / ".schema.md").exists()


def test_validate_kb_valid(tmp_path: Path) -> None:
    kb_path = tmp_path / "valid"
    create_kb_scaffold(kb_path, "valid")
    issues = validate_kb(kb_path)
    assert issues == []


def test_validate_kb_missing_files(tmp_path: Path) -> None:
    kb_path = tmp_path / "broken"
    kb_path.mkdir()
    issues = validate_kb(kb_path)
    assert len(issues) > 0
    assert any(".schema.md" in i for i in issues)
    assert any("raw" in i for i in issues)


def test_validate_kb_not_a_dir(tmp_path: Path) -> None:
    fake = tmp_path / "not-a-dir"
    fake.write_text("nope")
    issues = validate_kb(fake)
    assert any("Not a directory" in i for i in issues)
