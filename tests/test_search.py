"""Tests for search.py — BM25, vector, hybrid search, and snippet extraction."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003

import pytest

from llmwiki.kb import create_kb_scaffold
from llmwiki.search import (
    SearchResult,
    _extract_snippet,
    bm25_search,
    hybrid_search,
    vector_search,
)
from llmwiki.vectorize import embed_all
from llmwiki.wiki import write_page

# ── Fixtures ────────────────────────────────────────────────


@pytest.fixture()
def populated_kb(tmp_path: Path) -> Path:
    """KB with several wiki pages and vector embeddings."""
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")

    write_page(
        kb / "wiki" / "concepts" / "caching.md",
        (
            "# Caching\n\n"
            "Caching stores frequently accessed data in fast storage layers.\n\n"
            "## Cache Invalidation\n\n"
            "One of the hardest problems in computer science."
        ),
        {"title": "Caching", "type": "concept", "confidence": 0.8},
    )

    write_page(
        kb / "wiki" / "concepts" / "memoization.md",
        (
            "# Memoization\n\n"
            "Memoization is a technique where function results are cached.\n\n"
            "It is closely related to caching."
        ),
        {"title": "Memoization", "type": "concept", "confidence": 0.7},
    )

    write_page(
        kb / "wiki" / "entities" / "redis.md",
        (
            "# Redis\n\n"
            "Redis is an in-memory data structure store used as a database and cache.\n\n"
            "## Use Cases\n\n"
            "Session storage, pub/sub messaging, rate limiting."
        ),
        {"title": "Redis", "type": "entity", "confidence": 0.9},
    )

    write_page(
        kb / "wiki" / "entities" / "python.md",
        ("# Python\n\nPython is a high-level programming language known for simplicity."),
        {"title": "Python", "type": "entity", "confidence": 0.9},
    )

    embed_all(kb)
    return kb


# ── _extract_snippet ────────────────────────────────────────


def test_snippet_with_match() -> None:
    text = "This is a long text about caching strategies and patterns."
    snippet = _extract_snippet(text, "caching", max_len=40)
    assert "caching" in snippet.lower()


def test_snippet_no_match() -> None:
    text = "No relevant content here."
    snippet = _extract_snippet(text, "quantum", max_len=50)
    assert snippet  # falls back to start of text


def test_snippet_ellipsis() -> None:
    text = "x" * 100 + "TARGET" + "y" * 100
    snippet = _extract_snippet(text, "TARGET", max_len=50)
    assert "..." in snippet


def test_snippet_exact_start() -> None:
    text = "caching is the key concept."
    snippet = _extract_snippet(text, "caching", max_len=100)
    assert snippet.startswith("caching")


# ── BM25 search ────────────────────────────────────────────


def test_bm25_empty_kb(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    results = bm25_search("anything", kb)
    assert results == []


def test_bm25_finds_relevant_pages(populated_kb: Path) -> None:
    results = bm25_search("caching", populated_kb, top_n=5)
    assert len(results) >= 1
    titles = {r.page_title for r in results}
    assert "Caching" in titles


def test_bm25_ranks_best_match_first(populated_kb: Path) -> None:
    results = bm25_search("caching invalidation", populated_kb, top_n=5)
    assert results[0].page_title == "Caching"


def test_bm25_returns_search_result_type(populated_kb: Path) -> None:
    results = bm25_search("python", populated_kb, top_n=1)
    assert len(results) >= 1
    r = results[0]
    assert isinstance(r, SearchResult)
    assert r.source == "bm25"
    assert r.score > 0


def test_bm25_respects_top_n(populated_kb: Path) -> None:
    results = bm25_search("caching", populated_kb, top_n=1)
    assert len(results) <= 1


def test_bm25_no_results_for_nonsense(populated_kb: Path) -> None:
    results = bm25_search("xyzzy_totally_unique_gibberish", populated_kb)
    assert results == []


# ── Vector search ───────────────────────────────────────────


def test_vector_empty_collection(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    results = vector_search("anything", kb)
    assert results == []


def test_vector_finds_relevant(populated_kb: Path) -> None:
    results = vector_search("in-memory data store", populated_kb, top_n=5)
    assert len(results) >= 1
    # Redis is an in-memory store, should rank high
    page_paths = [r.page_path for r in results]
    assert any("redis" in p for p in page_paths)


def test_vector_returns_result_type(populated_kb: Path) -> None:
    results = vector_search("programming language", populated_kb, top_n=1)
    assert len(results) >= 1
    r = results[0]
    assert isinstance(r, SearchResult)
    assert r.source == "vector"
    assert 0 < r.score <= 1.0


def test_vector_respects_top_n(populated_kb: Path) -> None:
    results = vector_search("cache", populated_kb, top_n=2)
    assert len(results) <= 2


# ── Hybrid search ───────────────────────────────────────────


def test_hybrid_combines_results(populated_kb: Path) -> None:
    results = hybrid_search("caching redis", populated_kb, top_n=5)
    assert len(results) >= 1
    assert all(r.source == "hybrid" for r in results)


def test_hybrid_fallback_bm25_only(tmp_path: Path) -> None:
    """Hybrid falls back to BM25 if no vector store."""
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    write_page(
        kb / "wiki" / "concepts" / "test.md",
        "# Test\n\nContent about testing.",
        {
            "title": "Test",
            "type": "concept",
        },
    )
    write_page(
        kb / "wiki" / "concepts" / "alpha.md",
        "# Alpha\n\nAlpha topic content.",
        {
            "title": "Alpha",
            "type": "concept",
        },
    )
    write_page(
        kb / "wiki" / "concepts" / "beta.md",
        "# Beta\n\nBeta topic content.",
        {
            "title": "Beta",
            "type": "concept",
        },
    )
    # No embed_all — vector store is empty; BM25 needs 3+ docs for positive IDF
    results = hybrid_search("testing", kb, top_n=5)
    assert len(results) >= 1


def test_hybrid_scores_descending(populated_kb: Path) -> None:
    results = hybrid_search("caching", populated_kb, top_n=10)
    if len(results) > 1:
        for i in range(len(results) - 1):
            assert results[i].score >= results[i + 1].score


def test_hybrid_respects_top_n(populated_kb: Path) -> None:
    results = hybrid_search("cache", populated_kb, top_n=2)
    assert len(results) <= 2


def test_hybrid_empty_kb(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    create_kb_scaffold(kb, "test")
    results = hybrid_search("anything", kb)
    assert results == []
