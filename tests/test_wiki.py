"""Tests for wiki.py — page CRUD, frontmatter, wikilinks, log, index."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003 — used at runtime

import yaml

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

# ── Wikilink parsing ────────────────────────────────────────


def test_parse_wikilinks_simple() -> None:
    text = "See [[entity/redis]] for details."
    links = parse_wikilinks(text)
    assert links == [("entity/redis", None)]


def test_parse_wikilinks_with_alias() -> None:
    text = "Check [[entity/redis|Redis]] and [[concepts/caching|Caching]]."
    links = parse_wikilinks(text)
    assert links == [("entity/redis", "Redis"), ("concepts/caching", "Caching")]


def test_parse_wikilinks_empty() -> None:
    assert parse_wikilinks("No links here.") == []


def test_parse_wikilinks_multiple() -> None:
    text = "[[a]], [[b|B]], [[c]]"
    links = parse_wikilinks(text)
    assert len(links) == 3
    assert links[0] == ("a", None)
    assert links[1] == ("b", "B")
    assert links[2] == ("c", None)


def test_resolve_wikilink_md_file(tmp_path: Path) -> None:
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "redis.md").write_text("# Redis")
    assert resolve_wikilink("redis", wiki) == wiki / "redis.md"


def test_resolve_wikilink_not_found(tmp_path: Path) -> None:
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    assert resolve_wikilink("nonexistent", wiki) is None


# ── Frontmatter ─────────────────────────────────────────────


def test_default_frontmatter_fields() -> None:
    fm = default_frontmatter("Test Page", page_type="entity", tags=["a"])
    assert fm["title"] == "Test Page"
    assert fm["type"] == "entity"
    assert fm["tags"] == ["a"]
    assert fm["confidence"] == 0.5
    assert fm["sources"] == []
    assert fm["supersedes"] == []
    assert "created" in fm
    assert "updated" in fm


# ── Page CRUD ───────────────────────────────────────────────


def test_write_and_read_page(tmp_path: Path) -> None:
    page = tmp_path / "test.md"
    write_page(page, "Hello world", {"title": "Test", "type": "concept", "tags": []})
    post = read_page(page)
    assert post.content == "Hello world"
    assert post.metadata["title"] == "Test"


def test_write_page_creates_dirs(tmp_path: Path) -> None:
    page = tmp_path / "deep" / "nested" / "page.md"
    write_page(page, "content")
    assert page.exists()


def test_write_page_updates_existing(tmp_path: Path) -> None:
    page = tmp_path / "update.md"
    write_page(page, "v1", {"title": "V1", "type": "concept", "tags": []})
    write_page(page, "v2", {"title": "V2"})
    post = read_page(page)
    assert post.content == "v2"
    assert post.metadata["title"] == "V2"


def test_read_missing_page_raises(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(FileNotFoundError):
        read_page(tmp_path / "nope.md")


def test_update_frontmatter(tmp_path: Path) -> None:
    page = tmp_path / "meta.md"
    write_page(page, "body", {"title": "Meta", "type": "concept", "tags": [], "confidence": 0.5})
    update_frontmatter(page, {"confidence": 0.9, "tags": ["updated"]})
    post = read_page(page)
    assert post.metadata["confidence"] == 0.9
    assert post.metadata["tags"] == ["updated"]
    assert post.content == "body"


# ── Log ─────────────────────────────────────────────────────


def test_append_log(tmp_path: Path) -> None:
    create_kb_scaffold(tmp_path / "kb", "test")
    kb = tmp_path / "kb"
    append_log(kb, "wrote a page")
    append_log(kb, "updated index")
    log_text = (kb / "log.md").read_text()
    assert "wrote a page" in log_text
    assert "updated index" in log_text
    # Two new entries (lines starting with -)
    new_entries = [line for line in log_text.splitlines() if line.startswith("- [")]
    assert len(new_entries) == 2


# ── Index rebuild ───────────────────────────────────────────


def test_rebuild_index_empty(tmp_path: Path) -> None:
    create_kb_scaffold(tmp_path / "kb", "test")
    kb = tmp_path / "kb"
    rebuild_index(kb)
    index_text = (kb / "wiki" / "index.md").read_text()
    assert "No pages yet" in index_text


def test_rebuild_index_with_pages(tmp_path: Path) -> None:
    create_kb_scaffold(tmp_path / "kb", "test")
    kb = tmp_path / "kb"

    # Write a couple of wiki pages
    write_page(
        kb / "wiki" / "concepts" / "caching.md",
        "Caching strategies",
        {"title": "Caching", "type": "concept", "tags": ["infra"]},
    )
    write_page(
        kb / "wiki" / "entities" / "redis.md",
        "Redis overview",
        {"title": "Redis", "type": "entity", "tags": ["db"]},
    )

    rebuild_index(kb)
    index_text = (kb / "wiki" / "index.md").read_text()

    assert "Caching" in index_text
    assert "Redis" in index_text
    assert "concept" in index_text
    assert "entity" in index_text
    # Has wikilinks
    assert "[[" in index_text


# ── Frontmatter roundtrip ──────────────────────────────────


def test_frontmatter_roundtrip_with_all_fields(tmp_path: Path) -> None:
    page = tmp_path / "full.md"
    meta = default_frontmatter(
        "Full Page", page_type="source", tags=["a", "b"], confidence=0.8, sources=["raw/x.md"]
    )
    write_page(page, "Full content", meta)
    post = read_page(page)

    assert post.metadata["title"] == "Full Page"
    assert post.metadata["type"] == "source"
    assert post.metadata["tags"] == ["a", "b"]
    assert post.metadata["confidence"] == 0.8
    assert post.metadata["sources"] == ["raw/x.md"]
    assert post.metadata["supersedes"] == []

    # The raw file should be valid YAML frontmatter
    raw = page.read_text()
    assert raw.startswith("---")
    parts = raw.split("---", 2)
    fm = yaml.safe_load(parts[1])
    assert fm["title"] == "Full Page"
