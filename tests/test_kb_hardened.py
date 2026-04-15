"""Hardened tests for kb.py — scaffold edge cases, validation, YAML safety."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003

import pytest
import yaml

from llmwiki.kb import create_kb_scaffold, validate_kb

# ── create_kb_scaffold edge cases ────────────────────────────


def test_scaffold_parent_dir_created(tmp_path: Path) -> None:
    deep = tmp_path / "a" / "b" / "c" / "kb"
    create_kb_scaffold(deep, "deep-kb")
    assert deep.exists()
    assert (deep / "wiki" / "index.md").exists()


def test_scaffold_empty_dir_allowed(tmp_path: Path) -> None:
    kb = tmp_path / "empty-kb"
    kb.mkdir()
    create_kb_scaffold(kb, "freshkb")
    assert (kb / ".schema.md").exists()


def test_scaffold_nonempty_dir_raises(tmp_path: Path) -> None:
    kb = tmp_path / "busy-kb"
    kb.mkdir()
    (kb / "existing.txt").write_text("blocker")
    with pytest.raises(FileExistsError, match="not empty"):
        create_kb_scaffold(kb, "fail")


def test_scaffold_creates_all_dirs(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "full")
    expected_dirs = [
        "raw/articles",
        "raw/papers",
        "raw/transcripts",
        "raw/assets",
        "wiki/entities",
        "wiki/concepts",
        "wiki/sources",
        "wiki/explorations",
        "sessions/archive",
        ".vector",
        ".obsidian",
    ]
    for d in expected_dirs:
        assert (kb / d).is_dir(), f"Missing directory: {d}"


def test_scaffold_creates_seed_files(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "seed")
    assert (kb / ".schema.md").exists()
    assert (kb / "wiki" / "index.md").exists()
    assert (kb / "log.md").exists()
    assert (kb / ".llmwiki.yaml").exists()


def test_scaffold_returns_resolved_path(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    result = create_kb_scaffold(kb, "test")
    assert result == kb.resolve()
    assert result.is_absolute()


# ── .llmwiki.yaml content safety ─────────────────────────────


def test_scaffold_yaml_roundtrip(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "my-kb", "A description", ["tag1", "tag2"])
    data = yaml.safe_load((kb / ".llmwiki.yaml").read_text())
    assert data["name"] == "my-kb"
    assert data["description"] == "A description"
    assert data["tags"] == ["tag1", "tag2"]


def test_scaffold_yaml_with_special_chars(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "kb: special", "desc: has 'quotes' and \"doubles\"", ["a:b"])
    data = yaml.safe_load((kb / ".llmwiki.yaml").read_text())
    assert data["name"] == "kb: special"
    assert "quotes" in data["description"]
    assert "a:b" in data["tags"]


def test_scaffold_yaml_with_unicode(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "知識ベース", "描述", ["タグ"])
    data = yaml.safe_load((kb / ".llmwiki.yaml").read_text())
    assert data["name"] == "知識ベース"


def test_scaffold_yaml_empty_tags(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "no-tags")
    data = yaml.safe_load((kb / ".llmwiki.yaml").read_text())
    assert data["tags"] == []


# ── validate_kb ──────────────────────────────────────────────


def test_validate_valid_scaffold(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "valid")
    issues = validate_kb(kb)
    assert issues == []


def test_validate_not_a_dir(tmp_path: Path) -> None:
    fake = tmp_path / "not-a-dir"
    fake.write_text("file, not dir")
    issues = validate_kb(fake)
    assert any("Not a directory" in i for i in issues)


def test_validate_nonexistent_path(tmp_path: Path) -> None:
    issues = validate_kb(tmp_path / "ghost")
    assert any("Not a directory" in i for i in issues)


def test_validate_missing_single_file(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "partial")
    (kb / ".schema.md").unlink()
    issues = validate_kb(kb)
    assert any(".schema.md" in i for i in issues)
    assert len(issues) == 1


def test_validate_missing_single_dir(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "partial")
    import shutil

    shutil.rmtree(kb / ".vector")
    issues = validate_kb(kb)
    assert any(".vector" in i for i in issues)


def test_validate_empty_dir(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    kb.mkdir()
    issues = validate_kb(kb)
    assert len(issues) >= 4


def test_validate_multiple_issues(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "broken")
    (kb / ".schema.md").unlink()
    (kb / "log.md").unlink()
    import shutil

    shutil.rmtree(kb / "raw")
    issues = validate_kb(kb)
    assert len(issues) == 3
    texts = " ".join(issues)
    assert ".schema.md" in texts
    assert "log.md" in texts
    assert "raw" in texts


# ── Schema content ───────────────────────────────────────────


def test_schema_contains_page_types(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    schema = (kb / ".schema.md").read_text()
    assert "entity" in schema
    assert "concept" in schema
    assert "source" in schema
    assert "exploration" in schema


def test_log_has_frontmatter(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    log = (kb / "log.md").read_text()
    assert log.startswith("---")
    assert "Operation Log" in log
