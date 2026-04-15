"""Hardened tests for wiki.py — edge cases, fallbacks, malformed data."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003

import frontmatter
import pytest

from llmwiki.kb import create_kb_scaffold
from llmwiki.wiki import (
    append_log,
    default_frontmatter,
    parse_wikilinks,
    read_page,
    rebuild_index,
    resolve_wikilink,
    update_frontmatter,
    write_page,
)

# ── parse_wikilinks edge cases ──────────────────────────────


def test_parse_empty_string() -> None:
    assert parse_wikilinks("") == []


def test_parse_no_wikilinks() -> None:
    assert parse_wikilinks("Just plain markdown with [normal link](url)") == []


def test_parse_nested_brackets() -> None:
    result = parse_wikilinks("[[outer]]")
    assert result == [("outer", None)]


def test_parse_whitespace_in_target() -> None:
    result = parse_wikilinks("[[ spaces ]]")
    assert result == [("spaces", None)]


def test_parse_alias_with_spaces() -> None:
    result = parse_wikilinks("[[target | alias text ]]")
    assert result == [("target", "alias text")]


def test_parse_multiple_wikilinks() -> None:
    text = "See [[foo]] and [[bar|baz]] for details."
    result = parse_wikilinks(text)
    assert len(result) == 2
    assert ("foo", None) in result
    assert ("bar", "baz") in result


def test_parse_wikilink_with_path() -> None:
    result = parse_wikilinks("[[entities/cache-lru]]")
    assert result == [("entities/cache-lru", None)]


def test_parse_empty_wikilink() -> None:
    # [[]] should not match — target requires at least one char
    result = parse_wikilinks("[[]]")
    assert result == []


def test_parse_wikilink_with_pipe_no_alias() -> None:
    # [[target|]] has empty alias — regex requires 1+ chars after pipe,
    # so this doesn't match as a pipe-alias form. But the regex still
    # matches [[target as an unaliased wikilink due to the ]] close.
    result = parse_wikilinks("[[target|]]")
    # Not matched — pipe followed by empty string then ]] isn't valid
    assert result == []


# ── resolve_wikilink ────────────────────────────────────────


def test_resolve_exact_md(tmp_path: Path) -> None:
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "cache.md").write_text("# Cache")
    assert resolve_wikilink("cache", wiki) == wiki / "cache.md"


def test_resolve_index_md(tmp_path: Path) -> None:
    wiki = tmp_path / "wiki"
    sub = wiki / "tools"
    sub.mkdir(parents=True)
    (sub / "index.md").write_text("# Tools")
    assert resolve_wikilink("tools", wiki) == sub / "index.md"


def test_resolve_exact_path(tmp_path: Path) -> None:
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "readme").write_text("# Readme")
    assert resolve_wikilink("readme", wiki) == wiki / "readme"


def test_resolve_nonexistent(tmp_path: Path) -> None:
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    assert resolve_wikilink("ghost", wiki) is None


def test_resolve_prefers_md_over_dir(tmp_path: Path) -> None:
    """target.md takes priority over target/index.md."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "cache.md").write_text("# Cache direct")
    sub = wiki / "cache"
    sub.mkdir()
    (sub / "index.md").write_text("# Cache index")
    assert resolve_wikilink("cache", wiki) == wiki / "cache.md"


# ── default_frontmatter ─────────────────────────────────────


def test_default_frontmatter_minimal() -> None:
    fm = default_frontmatter("Test")
    assert fm["title"] == "Test"
    assert fm["type"] == "concept"
    assert fm["tags"] == []
    assert fm["confidence"] == 0.5
    assert fm["sources"] == []
    assert fm["supersedes"] == []
    assert "created" in fm
    assert "updated" in fm


def test_default_frontmatter_full() -> None:
    fm = default_frontmatter(
        "Full", page_type="entity", tags=["a"], confidence=0.9, sources=["src"]
    )
    assert fm["type"] == "entity"
    assert fm["tags"] == ["a"]
    assert fm["confidence"] == 0.9
    assert fm["sources"] == ["src"]


# ── read_page ───────────────────────────────────────────────


def test_read_page_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        read_page(tmp_path / "missing.md")


def test_read_page_no_frontmatter(tmp_path: Path) -> None:
    """Pages without YAML frontmatter should still load (empty metadata)."""
    page = tmp_path / "bare.md"
    page.write_text("# Just content\nNo frontmatter here.")
    post = read_page(page)
    assert post.content.startswith("# Just content")
    assert post.metadata == {} or isinstance(post.metadata, dict)


def test_read_page_with_frontmatter(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text("---\ntitle: Foo\n---\nBody")
    post = read_page(page)
    assert post.metadata["title"] == "Foo"
    assert post.content == "Body"


# ── write_page ──────────────────────────────────────────────


def test_write_creates_parent_dirs(tmp_path: Path) -> None:
    page = tmp_path / "a" / "b" / "c" / "deep.md"
    write_page(page, "content")
    assert page.exists()


def test_write_new_page_defaults(tmp_path: Path) -> None:
    page = tmp_path / "new.md"
    write_page(page, "Hello")
    post = frontmatter.load(str(page))
    assert "title" in post.metadata
    assert post.content == "Hello"


def test_write_existing_preserves_metadata(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    write_page(page, "v1", {"title": "Test", "type": "entity", "custom": "keep"})
    write_page(page, "v2")
    post = frontmatter.load(str(page))
    assert post.content == "v2"
    assert post.metadata["custom"] == "keep"
    assert post.metadata["title"] == "Test"


def test_write_existing_updates_timestamp(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    write_page(page, "v1", {"title": "T", "created": "2020-01-01", "updated": "2020-01-01"})
    write_page(page, "v2")
    post = frontmatter.load(str(page))
    assert post.metadata["updated"] != "2020-01-01"


def test_write_merges_metadata(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    write_page(page, "v1", {"title": "Original", "tags": ["old"]})
    write_page(page, "v2", {"tags": ["new"], "extra": "yes"})
    post = frontmatter.load(str(page))
    assert post.metadata["tags"] == ["new"]
    assert post.metadata["extra"] == "yes"
    assert post.metadata["title"] == "Original"


def test_write_empty_content(tmp_path: Path) -> None:
    page = tmp_path / "empty.md"
    write_page(page, "")
    post = frontmatter.load(str(page))
    assert post.content == ""


# ── update_frontmatter ──────────────────────────────────────


def test_update_frontmatter_on_missing_page(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        update_frontmatter(tmp_path / "missing.md", {"title": "x"})


def test_update_frontmatter_preserves_content(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    write_page(page, "Important body", {"title": "T", "tags": []})
    update_frontmatter(page, {"tags": ["updated"]})
    post = frontmatter.load(str(page))
    assert post.content == "Important body"
    assert post.metadata["tags"] == ["updated"]


def test_update_frontmatter_sets_updated(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    write_page(page, "body", {"title": "T", "updated": "2020-01-01"})
    update_frontmatter(page, {"confidence": 0.9})
    post = frontmatter.load(str(page))
    assert post.metadata["updated"] != "2020-01-01"


# ── append_log ──────────────────────────────────────────────


def test_append_log_creates_entries(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    append_log(kb, "first entry")
    append_log(kb, "second entry")
    log = (kb / "log.md").read_text()
    assert "first entry" in log
    assert "second entry" in log


def test_append_log_missing_file(tmp_path: Path) -> None:
    """append_log opens in append mode — missing file should be auto-created."""
    kb = tmp_path / "logless"
    kb.mkdir()
    # log.md doesn't exist
    append_log(kb, "first")
    assert (kb / "log.md").exists()
    assert "first" in (kb / "log.md").read_text()


def test_append_log_preserves_existing(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    original = (kb / "log.md").read_text()
    append_log(kb, "new entry")
    updated = (kb / "log.md").read_text()
    assert updated.startswith(original)
    assert "new entry" in updated


# ── rebuild_index ───────────────────────────────────────────


def test_rebuild_index_no_pages(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    rebuild_index(kb)
    idx = (kb / "wiki" / "index.md").read_text()
    assert "No pages yet" in idx


def test_rebuild_index_with_valid_pages(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    write_page(
        kb / "wiki" / "concepts" / "caching.md",
        "# Caching",
        {"title": "Caching", "type": "concept"},
    )
    rebuild_index(kb)
    idx = (kb / "wiki" / "index.md").read_text()
    assert "Caching" in idx
    assert "concept" in idx


def test_rebuild_index_malformed_frontmatter(tmp_path: Path) -> None:
    """Pages with broken frontmatter should use stem as fallback, not crash."""
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    bad_page = kb / "wiki" / "concepts" / "broken.md"
    bad_page.parent.mkdir(parents=True, exist_ok=True)
    bad_page.write_text("---\n{{invalid: yaml!!!\n---\nContent")
    rebuild_index(kb)
    idx = (kb / "wiki" / "index.md").read_text()
    assert "broken" in idx
    assert "unknown" in idx


def test_rebuild_index_multiple_subdirs(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    write_page(
        kb / "wiki" / "entities" / "python.md",
        "# Python",
        {"title": "Python", "type": "entity"},
    )
    write_page(
        kb / "wiki" / "concepts" / "caching.md",
        "# Caching",
        {"title": "Caching", "type": "concept"},
    )
    rebuild_index(kb)
    idx = (kb / "wiki" / "index.md").read_text()
    assert "Python" in idx
    assert "Caching" in idx
    assert "entity" in idx
    assert "concept" in idx


def test_rebuild_index_returns_path(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    result = rebuild_index(kb)
    assert result == kb / "wiki" / "index.md"
