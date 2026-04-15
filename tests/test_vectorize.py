"""Tests for vectorize.py — chunking logic (unit) and ChromaDB integration."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003

from llmwiki.kb import create_kb_scaffold
from llmwiki.vectorize import (
    _make_chunk_id,
    _split_by_headings,
    _split_long_text,
    chunk_page,
    embed_all,
    embed_page,
)
from llmwiki.wiki import write_page

# ── _make_chunk_id ──────────────────────────────────────────


def test_chunk_id_deterministic() -> None:
    assert _make_chunk_id("wiki/concepts/foo.md", 0) == "wiki/concepts/foo.md::0"
    assert _make_chunk_id("wiki/concepts/foo.md", 3) == "wiki/concepts/foo.md::3"


# ── _split_by_headings ─────────────────────────────────────


def test_split_no_headings() -> None:
    result = _split_by_headings("Plain text.")
    assert result == [("", "Plain text.")]


def test_split_single_heading() -> None:
    result = _split_by_headings("# Title\nBody")
    assert len(result) == 1
    assert result[0][0] == "Title"


def test_split_multiple_headings() -> None:
    text = "# H1\nBody1\n## H2\nBody2"
    result = _split_by_headings(text)
    assert len(result) == 2
    assert result[0][0] == "H1"
    assert result[1][0] == "H2"


def test_split_preamble() -> None:
    text = "Preamble\n\n# Heading\nBody"
    result = _split_by_headings(text)
    assert len(result) == 2
    assert result[0] == ("", "Preamble")
    assert result[1][0] == "Heading"


# ── _split_long_text ────────────────────────────────────────


def test_split_short_text() -> None:
    result = _split_long_text("short", max_chars=100, overlap=20)
    assert result == ["short"]


def test_split_long_text_paragraphs() -> None:
    paragraphs = ["Para " + str(i) + " " * 50 for i in range(20)]
    text = "\n\n".join(paragraphs)
    pieces = _split_long_text(text, max_chars=200, overlap=50)
    assert len(pieces) > 1
    # All original content should be accessible
    joined = " ".join(pieces)
    assert "Para 0" in joined
    assert "Para 19" in joined


def test_split_overlap_present() -> None:
    paragraphs = [f"Paragraph-{i}-" + "x" * 80 for i in range(10)]
    text = "\n\n".join(paragraphs)
    pieces = _split_long_text(text, max_chars=300, overlap=100)
    assert len(pieces) > 1
    # Check overlap: last paragraph of piece N should appear in piece N+1
    for i in range(len(pieces) - 1):
        # At least some text should bridge the boundary
        last_para = pieces[i].split("\n\n")[-1]
        if len(last_para) <= 100:
            assert last_para in pieces[i + 1]


# ── chunk_page ──────────────────────────────────────────────


def test_chunk_page_missing_file(tmp_path: Path) -> None:
    assert chunk_page(tmp_path / "nope.md", tmp_path) == []


def test_chunk_page_basic(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "concepts" / "caching.md"
    write_page(
        page,
        "# Caching\n\nContent about caching.",
        {
            "title": "Caching",
            "type": "concept",
            "confidence": 0.7,
        },
    )
    chunks = chunk_page(page, kb)
    assert len(chunks) >= 1
    assert chunks[0].page_type == "concept"
    assert chunks[0].page_title == "Caching"
    assert chunks[0].confidence == 0.7
    assert "caching" in chunks[0].text.lower()


def test_chunk_page_metadata(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "entities" / "python.md"
    write_page(
        page,
        "# Python\n\nA language.",
        {
            "title": "Python",
            "type": "entity",
            "confidence": 0.9,
            "updated": "2024-01-15",
        },
    )
    chunks = chunk_page(page, kb)
    assert chunks[0].source_page == "wiki/entities/python.md"
    assert chunks[0].page_type == "entity"
    assert chunks[0].updated == "2024-01-15"


def test_chunk_page_large_splits(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "concepts" / "big.md"
    big_content = "# Big Page\n\n" + "\n\n".join([f"Section {i} content " * 100 for i in range(10)])
    write_page(page, big_content, {"title": "Big", "type": "concept"})
    chunks = chunk_page(page, kb, max_chars=500)
    assert len(chunks) > 1


def test_chunk_ids_unique(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "concepts" / "multi.md"
    content = "# Part 1\nContent 1\n## Part 2\nContent 2\n### Part 3\nContent 3"
    write_page(page, content, {"title": "Multi", "type": "concept"})
    chunks = chunk_page(page, kb)
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids))


# ── ChromaDB integration ────────────────────────────────────


def test_embed_page_roundtrip(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "concepts" / "test.md"
    write_page(
        page,
        "# Test\n\nTest content for embedding.",
        {
            "title": "Test",
            "type": "concept",
            "confidence": 0.8,
        },
    )
    n = embed_page(page, kb)
    assert n >= 1

    # Verify data is in ChromaDB
    from llmwiki.vectorize import _get_collection

    collection = _get_collection(kb)
    assert collection.count() == n


def test_embed_page_idempotent(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "concepts" / "idem.md"
    write_page(
        page,
        "# Idem\n\nIdempotent test.",
        {
            "title": "Idem",
            "type": "concept",
        },
    )
    n1 = embed_page(page, kb)
    n2 = embed_page(page, kb)  # re-embed same page
    assert n1 == n2

    from llmwiki.vectorize import _get_collection

    collection = _get_collection(kb)
    assert collection.count() == n1  # no duplicates


def test_embed_page_replaces_on_update(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    page = kb / "wiki" / "concepts" / "evolve.md"
    write_page(page, "# V1\n\nFirst version.", {"title": "Evolve", "type": "concept"})
    embed_page(page, kb)

    # Update the page with more content
    write_page(
        page,
        "# V2\n\nSecond version with more.\n\n## Extra\nDetails.",
        {
            "title": "Evolve",
            "type": "concept",
        },
    )
    n = embed_page(page, kb)

    from llmwiki.vectorize import _get_collection

    collection = _get_collection(kb)
    assert collection.count() == n  # old chunks replaced


def test_embed_all(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    write_page(
        kb / "wiki" / "concepts" / "a.md",
        "# A\nContent A",
        {
            "title": "A",
            "type": "concept",
        },
    )
    write_page(
        kb / "wiki" / "entities" / "b.md",
        "# B\nContent B",
        {
            "title": "B",
            "type": "entity",
        },
    )
    total = embed_all(kb)
    assert total >= 2

    from llmwiki.vectorize import _get_collection

    collection = _get_collection(kb)
    assert collection.count() == total


def test_embed_all_clears_previous(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    write_page(
        kb / "wiki" / "concepts" / "a.md",
        "# A\nOld",
        {
            "title": "A",
            "type": "concept",
        },
    )
    embed_all(kb)

    # Delete the page and rebuild
    (kb / "wiki" / "concepts" / "a.md").unlink()
    total = embed_all(kb)
    assert total == 0

    from llmwiki.vectorize import _get_collection

    collection = _get_collection(kb)
    assert collection.count() == 0


def test_embed_page_missing_file(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    assert embed_page(kb / "wiki" / "nope.md", kb) == 0
