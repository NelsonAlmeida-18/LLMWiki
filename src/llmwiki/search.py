"""Hybrid search: BM25 + vector + reciprocal rank fusion.

Design notes (MemPalace lessons applied):
- BM25 works standalone — no vectors needed for basic search
- Vector search gracefully falls back if collection is empty
- Reciprocal rank fusion combines both streams
- Lazy imports for heavy deps
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import frontmatter

# ── Result type ─────────────────────────────────────────────


@dataclass
class SearchResult:
    """A single search result with score and context."""

    page_path: str  # relative to KB root
    page_title: str
    page_type: str
    snippet: str
    score: float
    confidence: float
    source: str  # "bm25", "vector", "hybrid", "federated"
    kb_name: str = ""  # populated for federated search
    scope: str = "shared"  # "shared" or "private"


# ── BM25 search ────────────────────────────────────────────


def _build_bm25_corpus(kb_path: Path) -> list[tuple[str, dict[str, str]]]:
    """Build BM25 corpus from wiki pages. Returns [(text, metadata), ...]."""
    wiki_dir = kb_path / "wiki"
    if not wiki_dir.exists():
        return []

    corpus: list[tuple[str, dict[str, str]]] = []
    for md_file in sorted(wiki_dir.rglob("*.md")):
        if md_file.name == "index.md":
            continue
        try:
            post = frontmatter.load(str(md_file))
            title = str(post.metadata.get("title", md_file.stem))
            page_type = str(post.metadata.get("type", "unknown"))
            confidence = str(post.metadata.get("confidence", "0.5"))
            scope = str(post.metadata.get("scope", "shared"))
            rel = str(md_file.relative_to(kb_path))
            text = f"{title}\n\n{post.content}"
            corpus.append(
                (
                    text,
                    {
                        "page_path": rel,
                        "page_title": title,
                        "page_type": page_type,
                        "confidence": confidence,
                        "scope": scope,
                    },
                )
            )
        except Exception:  # noqa: S112 — skip malformed pages
            continue

    return corpus


def bm25_search(query: str, kb_path: Path, *, top_n: int = 10) -> list[SearchResult]:
    """Search wiki pages using BM25 ranking."""
    from rank_bm25 import BM25Plus

    corpus = _build_bm25_corpus(kb_path)
    if not corpus:
        return []

    tokenized = [re.sub(r"\W+", " ", doc.lower()).split() for doc, _meta in corpus]
    bm25 = BM25Plus(tokenized)
    query_tokens = re.sub(r"\W+", " ", query.lower()).split()
    scores = bm25.get_scores(query_tokens)

    # Pair scores with corpus, sort descending
    scored = sorted(
        zip(scores, corpus, strict=True),
        key=lambda x: x[0],
        reverse=True,
    )

    results: list[SearchResult] = []
    for score, (text, meta) in scored[:top_n]:
        if score <= 0:
            break
        snippet = _extract_snippet(text, query, max_len=200)
        results.append(
            SearchResult(
                page_path=meta["page_path"],
                page_title=meta["page_title"],
                page_type=meta["page_type"],
                snippet=snippet,
                score=float(score),
                confidence=float(meta["confidence"]),
                source="bm25",
                scope=meta.get("scope", "shared"),
            )
        )

    return results


# ── Vector search ───────────────────────────────────────────


def vector_search(query: str, kb_path: Path, *, top_n: int = 10) -> list[SearchResult]:
    """Search wiki pages using vector similarity via ChromaDB."""
    from llmwiki.vectorize import _get_collection

    try:
        collection = _get_collection(kb_path)
        if collection.count() == 0:
            return []
    except Exception:  # graceful fallback if ChromaDB unavailable
        return []

    raw = collection.query(
        query_texts=[query],
        n_results=min(top_n, collection.count()),
        include=["documents", "metadatas", "distances"],
    )

    results: list[SearchResult] = []
    if not raw["documents"] or not raw["documents"][0]:
        return results

    for doc, meta, dist in zip(
        raw["documents"][0],
        raw["metadatas"][0],
        raw["distances"][0],
        strict=True,
    ):
        # ChromaDB cosine distance: 0 = identical, 2 = opposite
        # Convert to similarity score: 1 - (distance / 2)
        sim = 1.0 - (float(dist) / 2.0)
        results.append(
            SearchResult(
                page_path=str(meta.get("source_page", "")),
                page_title=str(meta.get("page_title", "")),
                page_type=str(meta.get("page_type", "")),
                snippet=doc[:200] if doc else "",
                score=sim,
                confidence=float(meta.get("confidence", 0.5)),
                source="vector",
            )
        )

    return results


# ── Graph search ────────────────────────────────────────────


def graph_search(
    seed_results: list[SearchResult],
    kb_path: Path,
    *,
    top_n: int = 10,
    max_depth: int = 1,
) -> list[SearchResult]:
    """Expand seed results by walking the knowledge graph.

    For each seed result, follows typed relationships to find structurally
    related pages, returning them as scored search results.
    """
    from llmwiki.graph import build_graph

    if not seed_results:
        return []

    graph = build_graph(kb_path)
    if not graph.nodes:
        return []

    seeds = [r.page_path for r in seed_results]
    reachable = graph.walk(seeds, max_depth=max_depth)

    # Remove pages already in seed results
    seed_set = set(seeds)
    new_pages = [p for p in reachable if p not in seed_set]

    results: list[SearchResult] = []
    for page_rel in new_pages[:top_n]:
        page_path = kb_path / page_rel
        if not page_path.exists():
            continue
        try:
            post = frontmatter.load(str(page_path))
            title = str(post.metadata.get("title", page_path.stem))
            page_type = str(post.metadata.get("type", "unknown"))
            confidence = float(post.metadata.get("confidence", 0.5))
            snippet = post.content[:200].strip() if post.content else ""
        except Exception:  # noqa: S112
            continue

        # Score based on number of edges connecting to seeds
        n_edges = sum(1 for e in graph.incoming(page_rel) if e.source in seed_set) + sum(1 for e in graph.outgoing(page_rel) if e.target in seed_set)
        score = float(n_edges)

        results.append(
            SearchResult(
                page_path=page_rel,
                page_title=title,
                page_type=page_type,
                snippet=snippet,
                score=score,
                confidence=confidence,
                source="graph",
            )
        )

    # Sort by score descending
    results.sort(key=lambda r: r.score, reverse=True)
    return results[:top_n]


# ── Reciprocal Rank Fusion ──────────────────────────────────

_RRF_K = 60  # standard RRF constant


def hybrid_search(
    query: str,
    kb_path: Path,
    *,
    top_n: int = 10,
) -> list[SearchResult]:
    """Combine BM25 and vector search with reciprocal rank fusion.

    Falls back to BM25-only if vector store is empty or unavailable.
    """
    bm25_results = bm25_search(query, kb_path, top_n=top_n * 2)
    vec_results = vector_search(query, kb_path, top_n=top_n * 2)

    if not bm25_results and not vec_results:
        return []
    if not vec_results:
        return bm25_results[:top_n]
    if not bm25_results:
        return vec_results[:top_n]

    # Build RRF scores keyed by page_path
    rrf_scores: dict[str, float] = {}
    result_map: dict[str, SearchResult] = {}

    for rank, r in enumerate(bm25_results):
        rrf_scores[r.page_path] = rrf_scores.get(r.page_path, 0) + 1.0 / (_RRF_K + rank + 1)
        result_map[r.page_path] = r

    for rank, r in enumerate(vec_results):
        rrf_scores[r.page_path] = rrf_scores.get(r.page_path, 0) + 1.0 / (_RRF_K + rank + 1)
        if r.page_path not in result_map:
            result_map[r.page_path] = r

    # 3rd stream: graph expansion from top BM25+vector seeds
    seed_results = bm25_results[:5] + vec_results[:5]
    graph_results = graph_search(seed_results, kb_path, top_n=top_n * 2)
    for rank, r in enumerate(graph_results):
        rrf_scores[r.page_path] = rrf_scores.get(r.page_path, 0) + 1.0 / (_RRF_K + rank + 1)
        if r.page_path not in result_map:
            result_map[r.page_path] = r

    # Sort by fused score
    ranked = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)

    results: list[SearchResult] = []
    for path, score in ranked[:top_n]:
        base = result_map[path]
        results.append(
            SearchResult(
                page_path=base.page_path,
                page_title=base.page_title,
                page_type=base.page_type,
                snippet=base.snippet,
                score=score,
                confidence=base.confidence,
                source="hybrid",
            )
        )

    return results


# ── Federated search ────────────────────────────────────────


def federated_search(
    query: str,
    registry: object,
    *,
    kb_names: list[str] | None = None,
    top_n: int = 10,
    mode: str = "hybrid",
    include_private: bool = False,
) -> list[SearchResult]:
    """Search across multiple knowledge bases with RRF merging.

    Parameters
    ----------
    query:
        The search query.
    registry:
        A :class:`llmwiki.config.Registry` instance.
    kb_names:
        Explicit list of KB names. ``None`` means *all* registered KBs.
    top_n:
        Number of results to return.
    mode:
        Per-KB search mode: ``hybrid``, ``bm25``, or ``vector``.
    include_private:
        When ``False`` (default), pages with ``scope: private`` are excluded
        from cross-KB (non-origin) results.
    """
    entries = registry.list_entries()  # type: ignore[union-attr]
    if kb_names is not None:
        entries = [e for e in entries if e.name in kb_names]

    if not entries:
        return []

    # Collect per-KB results
    all_results: list[tuple[str, list[SearchResult]]] = []
    for entry in entries:
        kb_path = Path(entry.path)
        if not kb_path.exists():
            continue
        if mode == "bm25":
            results = bm25_search(query, kb_path, top_n=top_n * 2)
        elif mode == "vector":
            results = vector_search(query, kb_path, top_n=top_n * 2)
        else:
            results = hybrid_search(query, kb_path, top_n=top_n * 2)
        # Tag each result with its KB origin
        for r in results:
            r.kb_name = entry.name
        all_results.append((entry.name, results))

    # RRF across all KBs
    rrf_scores: dict[str, float] = {}
    result_map: dict[str, SearchResult] = {}

    for _kb_name, results in all_results:
        for rank, r in enumerate(results):
            key = f"{r.kb_name}::{r.page_path}"
            rrf_scores[key] = rrf_scores.get(key, 0) + 1.0 / (_RRF_K + rank + 1)
            if key not in result_map:
                result_map[key] = r

    ranked = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)

    results_out: list[SearchResult] = []
    for key, score in ranked[:top_n]:
        base = result_map[key]
        if not include_private and base.scope == "private":
            continue
        results_out.append(
            SearchResult(
                page_path=base.page_path,
                page_title=base.page_title,
                page_type=base.page_type,
                snippet=base.snippet,
                score=score,
                confidence=base.confidence,
                source="federated",
                kb_name=base.kb_name,
                scope=base.scope,
            )
        )

    return results_out[:top_n]


# ── Helpers ─────────────────────────────────────────────────


def _extract_snippet(text: str, query: str, *, max_len: int = 200) -> str:
    """Extract a relevant snippet from text around the first query term match."""
    text_lower = text.lower()
    terms = query.lower().split()

    best_pos = -1
    for term in terms:
        pos = text_lower.find(term)
        if pos >= 0:
            best_pos = pos
            break

    if best_pos < 0:
        return text[:max_len].strip()

    start = max(0, best_pos - max_len // 2)
    end = min(len(text), start + max_len)
    snippet = text[start:end].strip()

    if start > 0:
        snippet = "..." + snippet
    if end < len(text):
        snippet = snippet + "..."

    return snippet
