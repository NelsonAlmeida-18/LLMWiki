"""Hardened tests for ingest.py — helper functions, edge cases, pipeline."""

from __future__ import annotations

from pathlib import Path

import pytest

from llmwiki.ingest import (
    ExtractedItem,
    SourceDoc,
    _as_str_list,
    _find_context,
    _slugify,
    _split_sections,
    detect_contradictions,
    extract_items,
    ingest_source,
    parse_source,
)
from llmwiki.kb import create_kb_scaffold
from llmwiki.wiki import write_page

# ── _slugify ────────────────────────────────────────────────


def test_slugify_basic() -> None:
    assert _slugify("Cache Invalidation") == "cache-invalidation"


def test_slugify_special_chars() -> None:
    assert _slugify("C++ Templates") == "c-templates"


def test_slugify_already_slugified() -> None:
    assert _slugify("already-a-slug") == "already-a-slug"


def test_slugify_leading_trailing_spaces() -> None:
    assert _slugify("  padded  ") == "padded"


def test_slugify_underscores() -> None:
    assert _slugify("some_thing_else") == "some-thing-else"


def test_slugify_empty() -> None:
    assert _slugify("") == ""


def test_slugify_unicode() -> None:
    result = _slugify("café latte")
    assert "caf" in result  # At minimum keeps alphanumeric


# ── _as_str_list ────────────────────────────────────────────


def test_as_str_list_with_list() -> None:
    assert _as_str_list(["a", "b"]) == ["a", "b"]


def test_as_str_list_with_empty_list() -> None:
    assert _as_str_list([]) == []


def test_as_str_list_with_list_containing_none() -> None:
    # None is falsy, should be filtered out
    assert _as_str_list(["a", None, "b"]) == ["a", "b"]


def test_as_str_list_with_string() -> None:
    assert _as_str_list("foo, bar, baz") == ["foo", "bar", "baz"]


def test_as_str_list_with_single_string() -> None:
    assert _as_str_list("single") == ["single"]


def test_as_str_list_with_empty_string() -> None:
    assert _as_str_list("") == []


def test_as_str_list_with_int() -> None:
    assert _as_str_list(42) == []


def test_as_str_list_with_none() -> None:
    assert _as_str_list(None) == []


def test_as_str_list_with_dict() -> None:
    assert _as_str_list({"key": "val"}) == []


def test_as_str_list_with_list_of_ints() -> None:
    result = _as_str_list([1, 2, 3])
    assert result == ["1", "2", "3"]


# ── _find_context ───────────────────────────────────────────


def test_find_context_basic() -> None:
    text = "Before text [[target]] after text."
    result = _find_context(text, "target")
    assert "[[target]]" in result


def test_find_context_not_found() -> None:
    assert _find_context("no wikilinks here", "missing") == ""


def test_find_context_at_start() -> None:
    text = "[[target]] is at the start."
    result = _find_context(text, "target")
    assert "[[target]]" in result
    assert not result.startswith("...")


def test_find_context_at_end() -> None:
    text = "Text ends with [[target]]"
    result = _find_context(text, "target")
    assert "[[target]]" in result
    assert not result.endswith("...")


def test_find_context_long_text() -> None:
    text = "x" * 200 + "[[target]]" + "y" * 200
    result = _find_context(text, "target", radius=50)
    assert result.startswith("...")
    assert result.endswith("...")
    assert "[[target]]" in result


def test_find_context_with_alias() -> None:
    text = "See [[target|alias]] for more"
    result = _find_context(text, "target")
    assert "[[target" in result


# ── _split_sections ─────────────────────────────────────────


def test_split_no_headings() -> None:
    sections = _split_sections("Just plain text.")
    assert len(sections) == 1
    assert sections[0].heading == ""
    assert sections[0].level == 0


def test_split_single_heading() -> None:
    sections = _split_sections("# Title\nContent here.")
    assert len(sections) == 1
    assert sections[0].heading == "Title"
    assert sections[0].level == 1


def test_split_multiple_headings() -> None:
    text = "# H1\nContent1\n## H2\nContent2\n### H3\nContent3"
    sections = _split_sections(text)
    assert len(sections) == 3
    assert sections[0].heading == "H1"
    assert sections[1].heading == "H2"
    assert sections[2].heading == "H3"


def test_split_preamble_before_first_heading() -> None:
    text = "Preamble text.\n\n# First heading\nContent"
    sections = _split_sections(text)
    assert len(sections) == 2
    assert sections[0].heading == ""
    assert sections[0].content == "Preamble text."


def test_split_empty_string() -> None:
    sections = _split_sections("")
    assert len(sections) == 1
    assert sections[0].content == ""


# ── parse_source ────────────────────────────────────────────


def test_parse_source_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        parse_source(tmp_path / "nope.md")


def test_parse_source_no_frontmatter(tmp_path: Path) -> None:
    src = tmp_path / "bare.md"
    src.write_text("# Just Content\nNo frontmatter.")
    doc = parse_source(src)
    assert doc.title == "Bare"  # stem title-cased
    assert doc.metadata == {}


def test_parse_source_with_frontmatter(tmp_path: Path) -> None:
    src = tmp_path / "source.md"
    src.write_text("---\ntitle: My Source\ntags:\n  - ai\n---\n# Content\nBody")
    doc = parse_source(src)
    assert doc.title == "My Source"
    assert doc.metadata["tags"] == ["ai"]
    assert len(doc.sections) >= 1


def test_parse_source_entities_in_frontmatter(tmp_path: Path) -> None:
    src = tmp_path / "ent.md"
    src.write_text("---\ntitle: E\nentities:\n  - Python\n  - Rust\n---\n# Body\nText")
    doc = parse_source(src)
    assert doc.metadata["entities"] == ["Python", "Rust"]


# ── extract_items ───────────────────────────────────────────


def test_extract_from_frontmatter_entities() -> None:
    doc = SourceDoc(
        path=Path("test.md"),
        title="Test",
        content="",
        metadata={"entities": ["Python", "Rust"]},
        sections=[],
    )
    items = extract_items(doc)
    names = [i.name for i in items]
    assert "Python" in names
    assert "Rust" in names
    assert all(i.page_type == "entity" for i in items)


def test_extract_from_frontmatter_concepts() -> None:
    doc = SourceDoc(
        path=Path("test.md"),
        title="Test",
        content="",
        metadata={"concepts": ["caching", "memoization"]},
        sections=[],
    )
    items = extract_items(doc)
    assert all(i.page_type == "concept" for i in items)


def test_extract_dedup_same_name() -> None:
    doc = SourceDoc(
        path=Path("test.md"),
        title="Test",
        content="See [[entities/Python]] in the text.",
        metadata={"entities": ["Python"]},
        sections=[],
    )
    items = extract_items(doc)
    python_items = [i for i in items if _slugify(i.name) == "python"]
    assert len(python_items) == 1


def test_extract_wikilink_with_entity_prefix() -> None:
    doc = SourceDoc(
        path=Path("test.md"),
        title="Test",
        content="Check [[entities/redis]] for caching.",
        metadata={},
        sections=[],
    )
    items = extract_items(doc)
    assert any(i.name == "redis" and i.page_type == "entity" for i in items)


def test_extract_wikilink_with_concept_prefix() -> None:
    doc = SourceDoc(
        path=Path("test.md"),
        title="Test",
        content="About [[concepts/caching]].",
        metadata={},
        sections=[],
    )
    items = extract_items(doc)
    assert any(i.name == "caching" and i.page_type == "concept" for i in items)


def test_extract_unprefixed_wikilink_defaults_concept() -> None:
    doc = SourceDoc(
        path=Path("test.md"),
        title="Test",
        content="Covers [[design patterns]].",
        metadata={},
        sections=[],
    )
    items = extract_items(doc)
    assert any(i.page_type == "concept" for i in items)


def test_extract_comma_string_entities() -> None:
    doc = SourceDoc(
        path=Path("test.md"),
        title="Test",
        content="",
        metadata={"entities": "Python, Rust, Go"},
        sections=[],
    )
    items = extract_items(doc)
    names = [i.name for i in items]
    assert "Python" in names
    assert "Rust" in names
    assert "Go" in names


# ── detect_contradictions ───────────────────────────────────


def test_no_contradictions_no_existing_pages(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    items = [ExtractedItem(name="new-thing", page_type="entity", context="", confidence=0.5)]
    result = detect_contradictions(kb, items)
    assert result == []


def test_contradiction_on_confidence(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "entities" / "python.md"
    write_page(page, "# Python", {"title": "Python", "type": "entity", "confidence": 0.9})

    items = [ExtractedItem(name="Python", page_type="entity", context="", confidence=0.5)]
    result = detect_contradictions(kb, items)
    assert len(result) == 1
    assert result[0].field == "confidence"


def test_contradiction_on_type(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "concepts" / "caching.md"
    write_page(page, "# Caching", {"title": "Caching", "type": "concept", "confidence": 0.5})

    items = [ExtractedItem(name="caching", page_type="entity", context="", confidence=0.5)]
    # page_type=entity but existing has type=concept — type mismatch
    # But the path is in concepts/ while page_type=entity looks in entities/
    # So no contradiction since the page path won't match
    result = detect_contradictions(kb, items)
    assert result == []  # different subdir, no match


def test_dual_contradiction(tmp_path: Path) -> None:
    """Both confidence and type can conflict on the same page."""
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "entities" / "python.md"
    write_page(page, "# Python", {"title": "Python", "type": "concept", "confidence": 0.9})

    items = [ExtractedItem(name="Python", page_type="entity", context="", confidence=0.5)]
    result = detect_contradictions(kb, items)
    assert len(result) == 2
    fields = {c.field for c in result}
    assert "confidence" in fields
    assert "type" in fields


def test_no_contradiction_within_threshold(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "entities" / "python.md"
    write_page(page, "# Python", {"title": "Python", "type": "entity", "confidence": 0.6})

    items = [ExtractedItem(name="Python", page_type="entity", context="", confidence=0.5)]
    result = detect_contradictions(kb, items)
    assert result == []


# ── ingest_source orchestrator ──────────────────────────────


def test_ingest_creates_source_page(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    src = tmp_path / "article.md"
    src.write_text("---\ntitle: Article\n---\n# Content\nBody text.")

    result = ingest_source(src, kb)
    assert result.source_page.exists()
    assert "sources" in str(result.source_page)


def test_ingest_copies_to_raw(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    src = tmp_path / "article.md"
    src.write_text("---\ntitle: Article\n---\n# Content")

    ingest_source(src, kb, copy_to_raw=True)
    assert (kb / "raw" / "articles" / "article.md").exists()


def test_ingest_no_copy(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    src = tmp_path / "article.md"
    src.write_text("---\ntitle: Article\n---\n# Content")

    ingest_source(src, kb, copy_to_raw=False)
    assert not (kb / "raw" / "articles" / "article.md").exists()


def test_ingest_raw_copy_dedup(tmp_path: Path) -> None:
    """Second ingest should not overwrite the raw copy."""
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    src = tmp_path / "article.md"
    src.write_text("---\ntitle: Article\n---\n# V1")

    ingest_source(src, kb, copy_to_raw=True)
    raw = kb / "raw" / "articles" / "article.md"
    v1_content = raw.read_text()

    src.write_text("---\ntitle: Article\n---\n# V2 updated")
    ingest_source(src, kb, copy_to_raw=True)
    assert raw.read_text() == v1_content  # not overwritten


def test_ingest_creates_entity_pages(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    src = tmp_path / "article.md"
    src.write_text("---\ntitle: Article\nentities:\n  - Python\n  - Rust\n---\n# Body\nText")

    result = ingest_source(src, kb)
    assert len(result.created_pages) == 2
    assert (kb / "wiki" / "entities" / "python.md").exists()
    assert (kb / "wiki" / "entities" / "rust.md").exists()


def test_ingest_skips_existing_entities(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    # Pre-create Python page
    write_page(
        kb / "wiki" / "entities" / "python.md",
        "# Python",
        {"title": "Python", "type": "entity", "confidence": 0.5},
    )
    src = tmp_path / "article.md"
    src.write_text("---\ntitle: Article\nentities:\n  - Python\n---\n# Body\nText")

    result = ingest_source(src, kb)
    assert "Python" in result.skipped


def test_ingest_missing_source(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    with pytest.raises(FileNotFoundError):
        ingest_source(tmp_path / "nope.md", kb)


def test_ingest_missing_kb(tmp_path: Path) -> None:
    src = tmp_path / "article.md"
    src.write_text("---\ntitle: A\n---\n# X")
    with pytest.raises(FileNotFoundError):
        ingest_source(src, tmp_path / "no-kb")


def test_ingest_updates_log(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    src = tmp_path / "article.md"
    src.write_text("---\ntitle: Article\n---\n# Content")

    ingest_source(src, kb)
    log = (kb / "log.md").read_text()
    assert "ingest" in log
    assert "article.md" in log


def test_ingest_updates_index(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    src = tmp_path / "article.md"
    src.write_text("---\ntitle: My Article\n---\n# Content")

    ingest_source(src, kb)
    idx = (kb / "wiki" / "index.md").read_text()
    assert "My Article" in idx or "article" in idx.lower()
