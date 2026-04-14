"""Tests for ingest.py — source parsing, extraction, contradiction detection, pipeline."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003 — used at runtime

from llmwiki.ingest import (
    ExtractedItem,
    _slugify,
    _split_sections,
    detect_contradictions,
    extract_items,
    ingest_source,
    parse_source,
)
from llmwiki.kb import create_kb_scaffold
from llmwiki.wiki import read_page, write_page

# ── Fixtures ────────────────────────────────────────────────

_SOURCE_WITH_FM = """\
---
title: Redis Caching Patterns
tags: [caching, redis]
entities: [Redis, Memcached]
concepts: [cache invalidation]
---
# Redis Caching Patterns

Comprehensive guide to [[entities/redis|Redis]] caching.

## Cache Invalidation

The concept of [[concepts/cache-invalidation|cache invalidation]] is crucial.

## TTL Strategies

Using [[concepts/ttl|TTL]] effectively.
"""

_SOURCE_NO_FM = """\
# Plain Article

Some intro text before headings.

## Section One

Content of section one.

## Section Two

Content of section two.
"""


# ── parse_source ────────────────────────────────────────────


def test_parse_source_with_frontmatter(tmp_path: Path) -> None:
    source = tmp_path / "redis.md"
    source.write_text(_SOURCE_WITH_FM)
    doc = parse_source(source)

    assert doc.title == "Redis Caching Patterns"
    assert doc.metadata["tags"] == ["caching", "redis"]
    assert doc.metadata["entities"] == ["Redis", "Memcached"]
    assert len(doc.sections) >= 3
    assert doc.path == source


def test_parse_source_without_frontmatter(tmp_path: Path) -> None:
    source = tmp_path / "plain.md"
    source.write_text(_SOURCE_NO_FM)
    doc = parse_source(source)

    assert doc.title == "Plain"
    assert doc.metadata == {}
    assert len(doc.sections) >= 2


def test_parse_source_missing_file(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(FileNotFoundError):
        parse_source(tmp_path / "nope.md")


# ── _split_sections ─────────────────────────────────────────


def test_split_sections_no_headings() -> None:
    sections = _split_sections("Just some plain text.")
    assert len(sections) == 1
    assert sections[0].heading == ""
    assert sections[0].level == 0


def test_split_sections_multiple_headings() -> None:
    text = "# One\nContent 1\n## Two\nContent 2\n## Three\nContent 3"
    sections = _split_sections(text)
    headings = [s.heading for s in sections]
    assert "One" in headings
    assert "Two" in headings
    assert "Three" in headings


def test_split_sections_content_before_heading() -> None:
    text = "Preamble text\n\n# First Heading\nBody"
    sections = _split_sections(text)
    assert sections[0].heading == ""
    assert "Preamble" in sections[0].content
    assert sections[1].heading == "First Heading"


# ── extract_items ────────────────────────────────────────────


def test_extract_items_from_frontmatter(tmp_path: Path) -> None:
    source = tmp_path / "source.md"
    source.write_text(_SOURCE_WITH_FM)
    doc = parse_source(source)
    items = extract_items(doc)

    entity_names = [i.name for i in items if i.page_type == "entity"]
    concept_names = [i.name for i in items if i.page_type == "concept"]

    assert "Redis" in entity_names
    assert "Memcached" in entity_names
    assert "cache invalidation" in concept_names


def test_extract_items_from_wikilinks(tmp_path: Path) -> None:
    source = tmp_path / "source.md"
    source.write_text(_SOURCE_WITH_FM)
    doc = parse_source(source)
    items = extract_items(doc)

    names = [i.name.lower() for i in items]
    assert "ttl" in names


def test_extract_items_deduplication(tmp_path: Path) -> None:
    source = tmp_path / "source.md"
    source.write_text(_SOURCE_WITH_FM)
    doc = parse_source(source)
    items = extract_items(doc)

    redis_items = [i for i in items if i.name.lower() == "redis"]
    assert len(redis_items) == 1

    ci_items = [i for i in items if "cache" in i.name.lower() and "invalidation" in i.name.lower()]
    assert len(ci_items) == 1


def test_extract_items_empty_doc(tmp_path: Path) -> None:
    source = tmp_path / "empty.md"
    source.write_text("Just some plain text with no metadata.")
    doc = parse_source(source)
    items = extract_items(doc)
    assert items == []


# ── detect_contradictions ────────────────────────────────────


def test_contradictions_no_existing_pages(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    items = [ExtractedItem(name="redis", page_type="entity", context="ctx", confidence=0.7)]
    contradictions = detect_contradictions(kb, items)
    assert contradictions == []


def test_contradictions_confidence_divergence(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    from llmwiki.wiki import default_frontmatter

    page = kb / "wiki" / "entities" / "redis.md"
    write_page(page, "Redis content", default_frontmatter("Redis", "entity", confidence=0.9))

    items = [ExtractedItem(name="redis", page_type="entity", context="ctx", confidence=0.5)]
    contradictions = detect_contradictions(kb, items)
    assert len(contradictions) == 1
    assert contradictions[0].field == "confidence"


def test_contradictions_type_mismatch(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    from llmwiki.wiki import default_frontmatter

    page = kb / "wiki" / "concepts" / "caching.md"
    write_page(page, "Caching", default_frontmatter("Caching", "entity"))

    items = [ExtractedItem(name="caching", page_type="concept", context="ctx")]
    contradictions = detect_contradictions(kb, items)
    assert len(contradictions) == 1
    assert contradictions[0].field == "type"


def test_contradictions_no_conflict(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    from llmwiki.wiki import default_frontmatter

    page = kb / "wiki" / "entities" / "redis.md"
    write_page(page, "Redis content", default_frontmatter("Redis", "entity", confidence=0.5))

    items = [ExtractedItem(name="redis", page_type="entity", context="ctx", confidence=0.5)]
    contradictions = detect_contradictions(kb, items)
    assert contradictions == []


# ── _slugify ─────────────────────────────────────────────────


def test_slugify_basic() -> None:
    assert _slugify("Redis") == "redis"
    assert _slugify("cache invalidation") == "cache-invalidation"
    assert _slugify("TTL Strategies") == "ttl-strategies"


def test_slugify_special_chars() -> None:
    assert _slugify("C++ Templates") == "c-templates"
    assert _slugify("  spaces  ") == "spaces"
    assert _slugify("under_score") == "under-score"


# ── ingest_source (integration) ──────────────────────────────


def test_ingest_full_pipeline(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    source = tmp_path / "redis.md"
    source.write_text(_SOURCE_WITH_FM)

    result = ingest_source(source, kb)

    assert result.source_page.exists()
    assert "sources" in str(result.source_page)

    assert len(result.created_pages) >= 3

    entity_pages = [p for p in result.created_pages if "entities" in str(p)]
    concept_pages = [p for p in result.created_pages if "concepts" in str(p)]
    assert len(entity_pages) >= 1
    assert len(concept_pages) >= 1

    raw_copy = kb / "raw" / "articles" / "redis.md"
    assert raw_copy.exists()

    log = (kb / "log.md").read_text()
    assert "ingest redis.md" in log

    index = (kb / "wiki" / "index.md").read_text()
    assert "redis" in index.lower()


def test_ingest_no_copy(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    source = tmp_path / "article.md"
    source.write_text("# Simple\n\nJust text.")

    ingest_source(source, kb, copy_to_raw=False)

    raw_copy = kb / "raw" / "articles" / "article.md"
    assert not raw_copy.exists()


def test_ingest_skips_existing_items(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    from llmwiki.wiki import default_frontmatter

    existing = kb / "wiki" / "entities" / "redis.md"
    write_page(existing, "Pre-existing", default_frontmatter("Redis", "entity"))

    source = tmp_path / "redis.md"
    source.write_text(_SOURCE_WITH_FM)

    result = ingest_source(source, kb)

    assert "Redis" in result.skipped


def test_ingest_missing_source_raises(tmp_path: Path) -> None:
    import pytest

    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    with pytest.raises(FileNotFoundError):
        ingest_source(tmp_path / "nope.md", kb)


def test_ingest_re_ingest_updates_source_page(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    source = tmp_path / "article.md"
    source.write_text("---\ntitle: My Article\n---\n# My Article\n\nOriginal.")

    r1 = ingest_source(source, kb)
    assert r1.updated_pages == []

    source.write_text("---\ntitle: My Article\n---\n# My Article\n\nRevised.")
    r2 = ingest_source(source, kb)
    assert len(r2.updated_pages) == 1

    post = read_page(r2.source_page)
    assert "Revised" not in post.content or "Original" not in post.content


def test_ingest_source_page_has_sections_and_refs(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    source = tmp_path / "redis.md"
    source.write_text(_SOURCE_WITH_FM)

    result = ingest_source(source, kb)
    post = read_page(result.source_page)

    assert "## Sections" in post.content
    assert "## Extracted References" in post.content
    assert "Cache Invalidation" in post.content
    assert "[[entities/" in post.content or "[[concepts/" in post.content
