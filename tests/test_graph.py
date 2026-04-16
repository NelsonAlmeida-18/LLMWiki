"""Tests for the knowledge graph module (Phase 10)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

    from typer.testing import CliRunner

from llmwiki.cli import app
from llmwiki.config import KBEntry, Registry
from llmwiki.graph import (
    RELATIONSHIP_TYPES,
    Edge,
    KnowledgeGraph,
    add_relationship,
    build_graph,
    compute_effective_confidence,
    decay_confidence,
    reinforce_confidence,
    remove_relationship,
)
from llmwiki.wiki import default_frontmatter, write_page

# ── Fixtures ────────────────────────────────────────────────


@pytest.fixture()
def wiki_kb(kb_scaffold: Path) -> Path:
    """Create a KB with several linked wiki pages."""
    wiki_dir = kb_scaffold / "wiki"

    # Create source page
    src_meta = default_frontmatter("My Source", "source", confidence=0.8)
    write_page(
        wiki_dir / "sources" / "my-source.md",
        "# My Source\n\n- [[entities/caching|Caching]]\n- [[concepts/performance|Performance]]\n",
        src_meta,
    )

    # Create entity page with explicit relationship
    ent_meta = default_frontmatter("Caching", "entity", confidence=0.7)
    ent_meta["relationships"] = [
        {
            "target": "wiki/concepts/performance.md",
            "type": "related_to",
            "confidence": 0.6,
            "source": "my-source.md",
            "updated": date.today().isoformat(),
        }
    ]
    write_page(
        wiki_dir / "entities" / "caching.md",
        "# Caching\n\nA caching mechanism.\n\n- [[sources/my-source|My Source]]\n",
        ent_meta,
    )

    # Create concept page
    con_meta = default_frontmatter("Performance", "concept", confidence=0.6)
    write_page(
        wiki_dir / "concepts" / "performance.md",
        "# Performance\n\nOptimization techniques.\n",
        con_meta,
    )

    # Create orphan page (no links to/from)
    orphan_meta = default_frontmatter("Orphan Page", "concept", confidence=0.3)
    write_page(
        wiki_dir / "concepts" / "orphan.md",
        "# Orphan Page\n\nNo links here.\n",
        orphan_meta,
    )

    return kb_scaffold


# ── KnowledgeGraph unit tests ───────────────────────────────


class TestKnowledgeGraphUnit:
    def test_add_edge(self) -> None:
        g = KnowledgeGraph()
        e = Edge(source="a.md", target="b.md", rel_type="uses")
        g.add_edge(e)
        assert len(g.edges) == 1
        assert "a.md" in g.nodes
        assert "b.md" in g.nodes

    def test_outgoing_incoming(self) -> None:
        g = KnowledgeGraph()
        g.add_edge(Edge(source="a.md", target="b.md", rel_type="uses"))
        g.add_edge(Edge(source="a.md", target="c.md", rel_type="depends_on"))
        g.add_edge(Edge(source="d.md", target="a.md", rel_type="references"))

        assert len(g.outgoing("a.md")) == 2
        assert len(g.incoming("a.md")) == 1
        assert len(g.incoming("b.md")) == 1

    def test_neighbors(self) -> None:
        g = KnowledgeGraph()
        g.add_edge(Edge(source="a.md", target="b.md", rel_type="uses"))
        g.add_edge(Edge(source="c.md", target="a.md", rel_type="references"))

        nbs = g.neighbors("a.md")
        assert "b.md" in nbs
        assert "c.md" in nbs
        assert "a.md" not in nbs

    def test_neighbors_filtered(self) -> None:
        g = KnowledgeGraph()
        g.add_edge(Edge(source="a.md", target="b.md", rel_type="uses"))
        g.add_edge(Edge(source="a.md", target="c.md", rel_type="references"))

        nbs = g.neighbors("a.md", rel_type="uses")
        assert nbs == ["b.md"]

    def test_walk_bfs(self) -> None:
        g = KnowledgeGraph()
        g.add_edge(Edge(source="a.md", target="b.md", rel_type="uses"))
        g.add_edge(Edge(source="b.md", target="c.md", rel_type="uses"))
        g.add_edge(Edge(source="c.md", target="d.md", rel_type="uses"))

        # depth=1 — gets a, b
        r1 = g.walk(["a.md"], max_depth=1)
        assert "b.md" in r1
        assert "c.md" not in r1

        # depth=2 — gets a, b, c
        r2 = g.walk(["a.md"], max_depth=2)
        assert "c.md" in r2
        assert "d.md" not in r2

    def test_orphans(self) -> None:
        g = KnowledgeGraph()
        g.add_edge(Edge(source="a.md", target="b.md", rel_type="uses"))

        all_pages = {"a.md", "b.md", "orphan.md"}
        assert g.orphans(all_pages) == {"orphan.md"}


# ── Graph building from wiki ────────────────────────────────


class TestBuildGraph:
    def test_build_empty_kb(self, kb_scaffold: Path) -> None:
        graph = build_graph(kb_scaffold)
        assert len(graph.edges) == 0

    def test_build_graph_from_wiki(self, wiki_kb: Path) -> None:
        graph = build_graph(wiki_kb)
        assert len(graph.edges) > 0

        # Explicit relationship: caching -> performance
        outgoing = graph.outgoing("wiki/entities/caching.md")
        rel_targets = [(e.target, e.rel_type) for e in outgoing]
        assert ("wiki/concepts/performance.md", "related_to") in rel_targets

    def test_wikilinks_become_references(self, wiki_kb: Path) -> None:
        graph = build_graph(wiki_kb)

        # source page has wikilinks to entities/caching and concepts/performance
        source_out = graph.outgoing("wiki/sources/my-source.md")
        ref_targets = {e.target for e in source_out if e.rel_type == "references"}
        assert "wiki/entities/caching.md" in ref_targets
        assert "wiki/concepts/performance.md" in ref_targets

    def test_orphan_detected(self, wiki_kb: Path) -> None:
        graph = build_graph(wiki_kb)
        wiki_dir = wiki_kb / "wiki"
        all_pages = {str(f.relative_to(wiki_kb)) for f in wiki_dir.rglob("*.md") if f.name != "index.md"}
        orphans = graph.orphans(all_pages)
        assert "wiki/concepts/orphan.md" in orphans


# ── Relationship CRUD ───────────────────────────────────────


class TestRelationshipCRUD:
    def test_add_and_remove_relationship(self, wiki_kb: Path) -> None:
        page = wiki_kb / "wiki" / "concepts" / "performance.md"
        add_relationship(page, "wiki/entities/caching.md", "depends_on", confidence=0.8)

        # Verify it's in the graph
        graph = build_graph(wiki_kb)
        out = graph.outgoing("wiki/concepts/performance.md")
        assert any(e.target == "wiki/entities/caching.md" and e.rel_type == "depends_on" for e in out)

        # Remove it
        assert remove_relationship(page, "wiki/entities/caching.md", "depends_on") is True

        # Verify it's gone
        graph2 = build_graph(wiki_kb)
        out2 = graph2.outgoing("wiki/concepts/performance.md")
        assert not any(e.target == "wiki/entities/caching.md" and e.rel_type == "depends_on" for e in out2)

    def test_remove_nonexistent_returns_false(self, wiki_kb: Path) -> None:
        page = wiki_kb / "wiki" / "concepts" / "performance.md"
        assert remove_relationship(page, "nonexistent.md", "uses") is False

    def test_add_invalid_type_raises(self, wiki_kb: Path) -> None:
        page = wiki_kb / "wiki" / "concepts" / "performance.md"
        with pytest.raises(ValueError, match="Unknown relationship type"):
            add_relationship(page, "wiki/entities/caching.md", "invalid_type")


# ── Confidence lifecycle ────────────────────────────────────


class TestConfidenceLifecycle:
    def test_no_decay_for_fresh_content(self) -> None:
        assert decay_confidence(0.8, 0) == 0.8

    def test_decay_half_life(self) -> None:
        # After 90 days (one half-life), confidence should be ~50% of original
        decayed = decay_confidence(1.0, 90)
        assert 0.45 <= decayed <= 0.55

    def test_decay_floor_at_0_1(self) -> None:
        # Very old content should floor at 0.1
        assert decay_confidence(0.5, 1000) == 0.1

    def test_reinforce_increases(self) -> None:
        result = reinforce_confidence(0.5, boost=0.2)
        assert result > 0.5
        assert result == pytest.approx(0.6)  # 0.5 + 0.5 * 0.2

    def test_reinforce_caps_at_1(self) -> None:
        result = reinforce_confidence(0.99, boost=0.5)
        assert result <= 1.0

    def test_compute_effective(self) -> None:
        today = date.today()
        assert compute_effective_confidence(0.8, today.isoformat()) == 0.8

        old_date = (today - timedelta(days=90)).isoformat()
        effective = compute_effective_confidence(0.8, old_date)
        assert effective < 0.8
        assert effective > 0.1

    def test_compute_effective_invalid_date(self) -> None:
        # Invalid date should return stored confidence
        assert compute_effective_confidence(0.7, "not-a-date") == 0.7


# ── Lint integration ────────────────────────────────────────


class TestLint:
    def test_lint_detects_orphans(self, wiki_kb: Path) -> None:
        from llmwiki.lint import lint_kb

        report = lint_kb(wiki_kb)
        orphan_issues = [i for i in report.issues if i.rule == "orphan"]
        orphan_pages = {i.page for i in orphan_issues}
        assert "wiki/concepts/orphan.md" in orphan_pages

    def test_lint_detects_broken_wikilinks(self, kb_scaffold: Path) -> None:
        from llmwiki.lint import lint_kb

        # Create page with a broken wikilink
        meta = default_frontmatter("Broken Links", "concept")
        write_page(
            kb_scaffold / "wiki" / "concepts" / "broken.md",
            "# Broken\n\nSee [[nonexistent-page]].\n",
            meta,
        )

        report = lint_kb(kb_scaffold)
        broken = [i for i in report.issues if i.rule == "broken-wikilink"]
        assert len(broken) >= 1
        assert any("nonexistent-page" in i.message for i in broken)

    def test_lint_detects_stale_confidence(self, kb_scaffold: Path) -> None:
        from llmwiki.lint import lint_kb

        # Create page with old date
        meta = default_frontmatter("Old Page", "concept", confidence=0.4)
        meta["updated"] = (date.today() - timedelta(days=365)).isoformat()
        write_page(
            kb_scaffold / "wiki" / "concepts" / "old-page.md",
            "# Old\n",
            meta,
        )

        report = lint_kb(kb_scaffold, stale_threshold=0.3)
        stale = [i for i in report.issues if i.rule == "stale-confidence"]
        assert len(stale) >= 1

    def test_lint_empty_kb(self, kb_scaffold: Path) -> None:
        from llmwiki.lint import lint_kb

        report = lint_kb(kb_scaffold)
        assert report.pages_checked == 0
        assert len(report.issues) == 0


# ── CLI: backlinks command ──────────────────────────────────


class TestCLIBacklinks:
    def test_backlinks_text(self, wiki_kb: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(wiki_kb), description="test"))

        result = runner.invoke(
            app,
            [
                "backlinks",
                "wiki/entities/caching.md",
                "--kb",
                "test-kb",
            ],
        )
        assert result.exit_code == 0

    def test_backlinks_json(self, wiki_kb: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(wiki_kb), description="test"))

        result = runner.invoke(
            app,
            [
                "backlinks",
                "wiki/entities/caching.md",
                "--kb",
                "test-kb",
                "--format",
                "json",
            ],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert isinstance(data, list)


# ── CLI: graph command ──────────────────────────────────────


class TestCLIGraph:
    def test_graph_text(self, wiki_kb: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(wiki_kb), description="test"))

        result = runner.invoke(
            app,
            [
                "graph",
                "wiki/entities/caching.md",
                "--kb",
                "test-kb",
            ],
        )
        assert result.exit_code == 0

    def test_graph_json(self, wiki_kb: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(wiki_kb), description="test"))

        result = runner.invoke(
            app,
            [
                "graph",
                "wiki/entities/caching.md",
                "--kb",
                "test-kb",
                "--format",
                "json",
            ],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "reachable" in data
        assert "outgoing" in data
        assert "incoming" in data


# ── CLI: lint command ───────────────────────────────────────


class TestCLILint:
    def test_lint_text(self, wiki_kb: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(wiki_kb), description="test"))

        result = runner.invoke(
            app,
            [
                "lint",
                "--kb",
                "test-kb",
            ],
        )
        assert result.exit_code == 0

    def test_lint_json(self, wiki_kb: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(wiki_kb), description="test"))

        result = runner.invoke(
            app,
            [
                "lint",
                "--kb",
                "test-kb",
                "--format",
                "json",
            ],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "pages_checked" in data
        assert "issues" in data


# ── Graph search integration ────────────────────────────────


class TestGraphSearch:
    def test_graph_search_expands_seeds(self, wiki_kb: Path) -> None:
        from llmwiki.search import SearchResult, graph_search

        seed = SearchResult(
            page_path="wiki/sources/my-source.md",
            page_title="My Source",
            page_type="source",
            snippet="",
            score=1.0,
            confidence=0.8,
            source="bm25",
        )
        results = graph_search([seed], wiki_kb, top_n=10)
        # Should find pages linked from my-source via wikilinks
        found_paths = {r.page_path for r in results}
        assert len(found_paths) > 0

    def test_graph_search_empty_seeds(self, wiki_kb: Path) -> None:
        from llmwiki.search import graph_search

        results = graph_search([], wiki_kb)
        assert results == []


# ── Ingest writes relationships ─────────────────────────────


class TestIngestRelationships:
    def test_ingest_creates_typed_relationships(self, kb_scaffold: Path, tmp_path: Path) -> None:
        source_file = tmp_path / "article.md"
        source_file.write_text(
            "---\ntitle: Test Article\nentities:\n  - Redis\nconcepts:\n  - Caching\n---\n# Test Article\n\nRedis is used for caching.\n"
        )

        from llmwiki.ingest import ingest_source

        result = ingest_source(source_file, kb_scaffold)
        assert len(result.created_pages) >= 1

        # Source page should have relationships in frontmatter
        import frontmatter

        source_page = result.source_page
        post = frontmatter.load(str(source_page))
        rels = post.metadata.get("relationships", [])
        assert len(rels) > 0
        # All relationships should have a type and target
        for r in rels:
            assert "target" in r
            assert "type" in r


# ── Relationship types ──────────────────────────────────────


class TestRelationshipTypes:
    def test_all_types_defined(self) -> None:
        expected = {
            "uses",
            "depends_on",
            "related_to",
            "contradicts",
            "supersedes",
            "caused",
            "fixed",
            "references",
        }
        assert expected == RELATIONSHIP_TYPES
