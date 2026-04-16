"""Intra-KB knowledge graph — typed relationships, backlinks, and graph traversal.

The graph is built lazily from frontmatter ``relationships`` fields and parsed
wikilinks across all wiki pages.  It lives in memory only — the source of truth
is always the page frontmatter.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path  # noqa: TC003 — used at runtime

import frontmatter

from llmwiki.wiki import parse_wikilinks, resolve_wikilink

# ── Relationship types ──────────────────────────────────────

RELATIONSHIP_TYPES: set[str] = {
    "uses",
    "depends_on",
    "related_to",
    "contradicts",
    "supersedes",
    "caused",
    "fixed",
    "references",
}

# ── Data types ──────────────────────────────────────────────


@dataclass
class Edge:
    """A directed, typed relationship between two pages."""

    source: str  # relative path from KB root, e.g. "wiki/concepts/caching.md"
    target: str
    rel_type: str  # one of RELATIONSHIP_TYPES
    confidence: float = 0.5
    source_doc: str = ""  # which ingest/source produced the edge
    updated: str = ""  # ISO date


@dataclass
class KnowledgeGraph:
    """In-memory directed graph of page relationships."""

    edges: list[Edge] = field(default_factory=list)
    # Adjacency indices — lazily built
    _forward: dict[str, list[Edge]] = field(default_factory=dict, repr=False)
    _backward: dict[str, list[Edge]] = field(default_factory=dict, repr=False)
    _nodes: set[str] = field(default_factory=set, repr=False)

    # ── Build ───────────────────────────────────────────────

    def add_edge(self, edge: Edge) -> None:
        """Add an edge and update indices."""
        self.edges.append(edge)
        self._forward.setdefault(edge.source, []).append(edge)
        self._backward.setdefault(edge.target, []).append(edge)
        self._nodes.add(edge.source)
        self._nodes.add(edge.target)

    @property
    def nodes(self) -> set[str]:
        return set(self._nodes)

    # ── Queries ─────────────────────────────────────────────

    def outgoing(self, page: str) -> list[Edge]:
        """All edges originating from *page*."""
        return list(self._forward.get(page, []))

    def incoming(self, page: str) -> list[Edge]:
        """All edges pointing to *page* (backlinks)."""
        return list(self._backward.get(page, []))

    def neighbors(self, page: str, *, rel_type: str | None = None) -> list[str]:
        """Pages reachable in one hop from *page* (both directions).

        Optionally filter by relationship type.
        """
        result: set[str] = set()
        for e in self._forward.get(page, []):
            if rel_type is None or e.rel_type == rel_type:
                result.add(e.target)
        for e in self._backward.get(page, []):
            if rel_type is None or e.rel_type == rel_type:
                result.add(e.source)
        result.discard(page)
        return sorted(result)

    def walk(self, seeds: list[str], *, max_depth: int = 2, rel_type: str | None = None) -> list[str]:
        """BFS walk from *seeds*, returning all reachable pages up to *max_depth*."""
        visited: set[str] = set(seeds)
        frontier = list(seeds)
        for _ in range(max_depth):
            next_frontier: list[str] = []
            for page in frontier:
                for nb in self.neighbors(page, rel_type=rel_type):
                    if nb not in visited:
                        visited.add(nb)
                        next_frontier.append(nb)
            frontier = next_frontier
            if not frontier:
                break
        return sorted(visited)

    def orphans(self, all_pages: set[str]) -> set[str]:
        """Pages that have no incoming or outgoing edges."""
        return all_pages - self._nodes


# ── Graph construction ──────────────────────────────────────


def build_graph(kb_path: Path) -> KnowledgeGraph:
    """Build the knowledge graph from all wiki pages.

    Reads:
    1. Explicit ``relationships`` lists in frontmatter
    2. Implicit wikilinks in page body text
    """
    graph = KnowledgeGraph()
    wiki_dir = kb_path / "wiki"
    if not wiki_dir.exists():
        return graph

    for md_file in sorted(wiki_dir.rglob("*.md")):
        if md_file.name == "index.md":
            continue
        try:
            post = frontmatter.load(str(md_file))
        except Exception:  # noqa: S112 — skip malformed
            continue

        page_rel = str(md_file.relative_to(kb_path))

        # 1. Explicit relationships from frontmatter
        for rel in _as_rel_list(post.metadata.get("relationships", [])):
            target = rel.get("target", "")
            if not target:
                continue
            graph.add_edge(
                Edge(
                    source=page_rel,
                    target=str(target),
                    rel_type=str(rel.get("type", "related_to")),
                    confidence=float(str(rel.get("confidence", 0.5))),
                    source_doc=str(rel.get("source", "")),
                    updated=str(rel.get("updated", "")),
                )
            )

        # 2. Implicit wikilinks → "references" edges
        for target_raw, _alias in parse_wikilinks(post.content):
            resolved = resolve_wikilink(target_raw, wiki_dir)
            if resolved is not None:
                target_rel = str(resolved.relative_to(kb_path))
            else:
                # Normalize unresolved target to expected path
                target_rel = f"wiki/{target_raw}" if not target_raw.endswith(".md") else target_raw
                if not target_rel.endswith(".md"):
                    target_rel += ".md"

            # Avoid self-links and duplicates with explicit rels
            if target_rel != page_rel:
                graph.add_edge(
                    Edge(
                        source=page_rel,
                        target=target_rel,
                        rel_type="references",
                        confidence=float(post.metadata.get("confidence", 0.5)),
                        updated=str(post.metadata.get("updated", "")),
                    )
                )

    return graph


def _as_rel_list(val: object) -> list[dict[str, object]]:
    """Coerce a frontmatter value to a list of relationship dicts."""
    if isinstance(val, list):
        return [d for d in val if isinstance(d, dict)]
    return []


# ── Relationship CRUD on pages ──────────────────────────────


def add_relationship(
    page_path: Path,
    target: str,
    rel_type: str,
    *,
    confidence: float = 0.5,
    source_doc: str = "",
) -> None:
    """Add a typed relationship to a page's frontmatter."""
    if rel_type not in RELATIONSHIP_TYPES:
        msg = f"Unknown relationship type: {rel_type!r}. Valid: {RELATIONSHIP_TYPES}"
        raise ValueError(msg)

    post = frontmatter.load(str(page_path))
    rels: list[dict[str, object]] = list(post.metadata.get("relationships", []))
    rels.append(
        {
            "target": target,
            "type": rel_type,
            "confidence": confidence,
            "source": source_doc,
            "updated": date.today().isoformat(),
        }
    )
    post.metadata["relationships"] = rels
    post.metadata["updated"] = date.today().isoformat()
    page_path.write_text(frontmatter.dumps(post))


def remove_relationship(page_path: Path, target: str, rel_type: str) -> bool:
    """Remove a specific relationship from a page. Returns True if found."""
    post = frontmatter.load(str(page_path))
    rels: list[dict[str, object]] = list(post.metadata.get("relationships", []))
    original_len = len(rels)
    rels = [r for r in rels if not (r.get("target") == target and r.get("type") == rel_type)]
    if len(rels) == original_len:
        return False
    post.metadata["relationships"] = rels
    post.metadata["updated"] = date.today().isoformat()
    page_path.write_text(frontmatter.dumps(post))
    return True


# ── Confidence lifecycle ────────────────────────────────────

_HALF_LIFE_DAYS = 90  # confidence halves every 90 days without reinforcement


def decay_confidence(confidence: float, days_since_update: int) -> float:
    """Apply Ebbinghaus-inspired exponential decay to a confidence score.

    Uses a half-life model: confidence decays by 50% every ``_HALF_LIFE_DAYS``.
    Returns the decayed score, floored at 0.1.
    """
    if days_since_update <= 0:
        return confidence
    decay = math.exp(-0.693 * days_since_update / _HALF_LIFE_DAYS)  # ln(2) ≈ 0.693
    return max(0.1, confidence * decay)


def reinforce_confidence(confidence: float, boost: float = 0.1) -> float:
    """Reinforce confidence when a claim is re-confirmed by a new source.

    Moves confidence toward 1.0 by *boost* fraction of the remaining gap.
    """
    gap = 1.0 - confidence
    return min(1.0, confidence + gap * boost)


def compute_effective_confidence(confidence: float, updated: str, *, reference_date: date | None = None) -> float:
    """Compute the effective confidence score accounting for time decay."""
    ref = reference_date or date.today()
    try:
        last_updated = date.fromisoformat(updated)
    except (ValueError, TypeError):
        return confidence
    days = (ref - last_updated).days
    return decay_confidence(confidence, days)
