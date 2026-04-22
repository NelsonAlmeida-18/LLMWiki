"""Tests for Phase 11 — Cross-KB Federation."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import frontmatter
import pytest

if TYPE_CHECKING:
    from pathlib import Path

    from typer.testing import CliRunner

from llmwiki.cli import app
from llmwiki.config import KBEntry, Registry
from llmwiki.federation import (
    detect_cross_kb_contradictions,
    detect_duplicates,
)
from llmwiki.kb import create_kb_scaffold
from llmwiki.search import federated_search
from llmwiki.wiki import (
    default_frontmatter,
    parse_cross_kb_wikilinks,
    parse_wikilinks,
    resolve_cross_kb_wikilink,
    write_page,
)

# ── Fixtures ────────────────────────────────────────────────


@pytest.fixture()
def two_kbs(tmp_path: Path, isolated_registry: Path) -> tuple[Path, Path, Registry]:
    """Create two KBs registered in the same registry."""
    kb_a = tmp_path / "kb-alpha"
    kb_b = tmp_path / "kb-beta"
    create_kb_scaffold(kb_a, "alpha", "Alpha KB", ["test"])
    create_kb_scaffold(kb_b, "beta", "Beta KB", ["test"])

    reg = Registry(registry_path=isolated_registry)
    reg.add(KBEntry(name="alpha", path=str(kb_a), description="Alpha KB"))
    reg.add(KBEntry(name="beta", path=str(kb_b), description="Beta KB"))
    return kb_a, kb_b, reg


@pytest.fixture()
def three_kbs(tmp_path: Path, isolated_registry: Path) -> tuple[Path, Path, Path, Registry]:
    """Create three KBs registered in the same registry."""
    kb_a = tmp_path / "kb-alpha"
    kb_b = tmp_path / "kb-beta"
    kb_c = tmp_path / "kb-gamma"
    create_kb_scaffold(kb_a, "alpha", "Alpha KB", ["test"])
    create_kb_scaffold(kb_b, "beta", "Beta KB", ["test"])
    create_kb_scaffold(kb_c, "gamma", "Gamma KB", ["test"])

    reg = Registry(registry_path=isolated_registry)
    reg.add(KBEntry(name="alpha", path=str(kb_a), description="Alpha KB"))
    reg.add(KBEntry(name="beta", path=str(kb_b), description="Beta KB"))
    reg.add(KBEntry(name="gamma", path=str(kb_c), description="Gamma KB"))
    return kb_a, kb_b, kb_c, reg


def _write_entity(kb_path: Path, name: str, page_type: str = "entity", confidence: float = 0.8, scope: str = "shared") -> Path:
    """Helper to write an entity/concept page in a KB."""
    import re

    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    subdir = "entities" if page_type == "entity" else "concepts"
    page_path = kb_path / "wiki" / subdir / f"{slug}.md"
    content = f"# {name}\n\nDescription of {name}.\n"
    metadata = default_frontmatter(
        title=name,
        page_type=page_type,
        confidence=confidence,
        scope=scope,
    )
    write_page(page_path, content, metadata)
    return page_path


# ══════════════════════════════════════════════════════════════
# 11.1 — KBEntry.related_kbs
# ══════════════════════════════════════════════════════════════


class TestKBEntryRelatedKBs:
    def test_default_empty(self) -> None:
        entry = KBEntry(name="test", path="/tmp/test")
        assert entry.related_kbs == []

    def test_roundtrip(self) -> None:
        entry = KBEntry(name="test", path="/tmp/test", related_kbs=["other"])
        d = entry.to_dict()
        assert d["related_kbs"] == ["other"]
        restored = KBEntry.from_dict(d)
        assert restored.related_kbs == ["other"]

    def test_from_dict_missing_field(self) -> None:
        entry = KBEntry.from_dict({"name": "test", "path": "/tmp/test"})
        assert entry.related_kbs == []

    def test_persist_through_registry(self, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        entry = KBEntry(name="test", path="/tmp/test", related_kbs=["other"])
        reg.add(entry)

        reg2 = Registry(registry_path=isolated_registry)
        loaded = reg2.get("test")
        assert loaded is not None
        assert loaded.related_kbs == ["other"]


# ══════════════════════════════════════════════════════════════
# 11.2 — CLI: kb relate / kb unrelate
# ══════════════════════════════════════════════════════════════


class TestKBRelate:
    def test_relate_two_kbs(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner, isolated_registry: Path) -> None:
        _kb_a, _kb_b, _reg = two_kbs
        result = runner.invoke(app, ["kb", "relate", "alpha", "beta"])
        assert result.exit_code == 0
        assert "Related" in result.output

        reg = Registry(registry_path=isolated_registry)
        assert "beta" in reg.get("alpha").related_kbs  # type: ignore[union-attr]
        assert "alpha" in reg.get("beta").related_kbs  # type: ignore[union-attr]

    def test_relate_idempotent(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        _kb_a, _kb_b, _reg = two_kbs
        runner.invoke(app, ["kb", "relate", "alpha", "beta"])
        result = runner.invoke(app, ["kb", "relate", "alpha", "beta"])
        assert result.exit_code == 0
        assert "already related" in result.output

    def test_relate_nonexistent_kb(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        result = runner.invoke(app, ["kb", "relate", "alpha", "nonexistent"])
        assert result.exit_code == 1
        assert "not found" in result.output

    def test_relate_self(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        result = runner.invoke(app, ["kb", "relate", "alpha", "alpha"])
        assert result.exit_code == 1
        assert "Cannot relate" in result.output

    def test_unrelate(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner, isolated_registry: Path) -> None:
        runner.invoke(app, ["kb", "relate", "alpha", "beta"])
        result = runner.invoke(app, ["kb", "unrelate", "alpha", "beta"])
        assert result.exit_code == 0
        assert "Unrelated" in result.output

        reg = Registry(registry_path=isolated_registry)
        assert "beta" not in reg.get("alpha").related_kbs  # type: ignore[union-attr]
        assert "alpha" not in reg.get("beta").related_kbs  # type: ignore[union-attr]

    def test_unrelate_not_related(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        result = runner.invoke(app, ["kb", "unrelate", "alpha", "beta"])
        assert result.exit_code == 0
        assert "were not related" in result.output

    def test_unrelate_nonexistent_kb(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        result = runner.invoke(app, ["kb", "unrelate", "alpha", "nonexistent"])
        assert result.exit_code == 1

    def test_kb_info_shows_related(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner, isolated_registry: Path) -> None:
        runner.invoke(app, ["kb", "relate", "alpha", "beta"])
        result = runner.invoke(app, ["kb", "info", "--kb", "alpha"])
        assert result.exit_code == 0
        assert "beta" in result.output


# ══════════════════════════════════════════════════════════════
# 11.3 — Cross-KB wikilink syntax
# ══════════════════════════════════════════════════════════════


class TestCrossKBWikilinks:
    def test_parse_cross_kb_link(self) -> None:
        text = "See [[kb:other-kb:concepts/caching]] for details."
        links = parse_cross_kb_wikilinks(text)
        assert len(links) == 1
        assert links[0] == ("other-kb", "concepts/caching", None)

    def test_parse_cross_kb_link_with_alias(self) -> None:
        text = "See [[kb:team-kb:entities/redis|Redis Cache]] for details."
        links = parse_cross_kb_wikilinks(text)
        assert len(links) == 1
        assert links[0] == ("team-kb", "entities/redis", "Redis Cache")

    def test_cross_kb_excluded_from_regular_parse(self) -> None:
        text = "Normal [[concepts/foo]] and cross [[kb:other:concepts/bar]]."
        regular = parse_wikilinks(text)
        assert len(regular) == 1
        assert regular[0][0] == "concepts/foo"

    def test_mixed_links(self) -> None:
        text = "See [[local-page]] and [[kb:remote:page|alias]] and [[another]]."
        regular = parse_wikilinks(text)
        cross = parse_cross_kb_wikilinks(text)
        assert len(regular) == 2
        assert len(cross) == 1

    def test_resolve_cross_kb_wikilink(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, kb_b, reg = two_kbs
        # Write a page in kb_b
        _write_entity(kb_b, "Redis", page_type="entity")

        resolved = resolve_cross_kb_wikilink("beta", "entities/redis", reg)
        assert resolved is not None
        assert resolved.exists()

    def test_resolve_cross_kb_wikilink_not_found(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        _kb_a, _kb_b, reg = two_kbs
        resolved = resolve_cross_kb_wikilink("beta", "entities/nonexistent", reg)
        assert resolved is None

    def test_resolve_cross_kb_wikilink_unknown_kb(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        _kb_a, _kb_b, reg = two_kbs
        resolved = resolve_cross_kb_wikilink("nonexistent-kb", "entities/redis", reg)
        assert resolved is None


# ══════════════════════════════════════════════════════════════
# 11.4 — Federated search
# ══════════════════════════════════════════════════════════════


class TestFederatedSearch:
    def test_federated_finds_across_kbs(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, kb_b, reg = two_kbs
        _write_entity(kb_a, "PostgreSQL", page_type="entity")
        _write_entity(kb_b, "MySQL", page_type="entity")

        results = federated_search("database", reg, mode="bm25")
        # Should be empty since "database" isn't in "PostgreSQL" or "MySQL" text directly
        # Let's write pages with the query in the content
        write_page(
            kb_a / "wiki" / "concepts" / "databases.md",
            "# Databases\n\nWe use PostgreSQL as our primary database.\n",
            default_frontmatter("Databases", "concept"),
        )
        write_page(
            kb_b / "wiki" / "concepts" / "storage.md",
            "# Storage\n\nMySQL is used for the database layer.\n",
            default_frontmatter("Storage", "concept"),
        )

        results = federated_search("database", reg, mode="bm25")
        assert len(results) >= 2
        kb_names = {r.kb_name for r in results}
        assert "alpha" in kb_names
        assert "beta" in kb_names

    def test_federated_tags_source(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, _kb_b, reg = two_kbs
        write_page(
            kb_a / "wiki" / "concepts" / "caching.md",
            "# Caching\n\nRedis caching pattern.\n",
            default_frontmatter("Caching", "concept"),
        )
        results = federated_search("caching", reg, mode="bm25")
        assert all(r.source == "federated" for r in results)
        assert all(r.kb_name != "" for r in results)

    def test_federated_empty_registries(self, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        results = federated_search("anything", reg, mode="bm25")
        assert results == []

    def test_federated_specific_kbs(self, three_kbs: tuple[Path, Path, Path, Registry]) -> None:
        kb_a, kb_b, kb_c, reg = three_kbs
        write_page(
            kb_a / "wiki" / "concepts" / "topic.md",
            "# Topic\n\nAlpha content about topic.\n",
            default_frontmatter("Topic", "concept"),
        )
        write_page(
            kb_b / "wiki" / "concepts" / "topic.md",
            "# Topic\n\nBeta content about topic.\n",
            default_frontmatter("Topic", "concept"),
        )
        write_page(
            kb_c / "wiki" / "concepts" / "topic.md",
            "# Topic\n\nGamma content about topic.\n",
            default_frontmatter("Topic", "concept"),
        )

        results = federated_search("topic", reg, kb_names=["alpha", "beta"], mode="bm25")
        kb_names = {r.kb_name for r in results}
        assert "gamma" not in kb_names

    def test_cli_federated_search_text(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        kb_a, _kb_b, _reg = two_kbs
        write_page(
            kb_a / "wiki" / "concepts" / "caching.md",
            "# Caching\n\nRedis caching pattern.\n",
            default_frontmatter("Caching", "concept"),
        )
        result = runner.invoke(app, ["search", "caching", "--kb", "all", "--mode", "bm25"])
        assert result.exit_code == 0
        assert "Federated Search" in result.output

    def test_cli_federated_search_json(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        kb_a, _kb_b, _reg = two_kbs
        write_page(
            kb_a / "wiki" / "concepts" / "caching.md",
            "# Caching\n\nRedis caching pattern.\n",
            default_frontmatter("Caching", "concept"),
        )
        result = runner.invoke(app, ["search", "caching", "--kb", "all", "--mode", "bm25", "-f", "json"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert isinstance(data, list)
        assert all("kb_name" in r for r in data)


# ══════════════════════════════════════════════════════════════
# 11.5 — Cross-KB entity deduplication
# ══════════════════════════════════════════════════════════════


class TestCrossKBDedup:
    def test_detects_same_entity(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, kb_b, reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="entity")

        dups = detect_duplicates(reg)
        assert len(dups) == 1
        assert dups[0].name == "redis"
        assert len(dups[0].occurrences) == 2
        kb_names = {o.kb_name for o in dups[0].occurrences}
        assert kb_names == {"alpha", "beta"}

    def test_no_dup_within_same_kb(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, _kb_b, reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        # No entity in kb_b
        dups = detect_duplicates(reg)
        assert len(dups) == 0

    def test_case_insensitive_matching(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, kb_b, reg = two_kbs
        _write_entity(kb_a, "PostgreSQL", page_type="entity")
        _write_entity(kb_b, "postgresql", page_type="entity")

        dups = detect_duplicates(reg)
        assert len(dups) == 1

    def test_dup_across_three_kbs(self, three_kbs: tuple[Path, Path, Path, Registry]) -> None:
        kb_a, kb_b, kb_c, reg = three_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="entity")
        _write_entity(kb_c, "Redis", page_type="entity")

        dups = detect_duplicates(reg)
        assert len(dups) == 1
        assert len(dups[0].occurrences) == 3

    def test_cli_duplicates_text(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        kb_a, kb_b, _reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="entity")

        result = runner.invoke(app, ["duplicates"])
        assert result.exit_code == 0
        assert "redis" in result.output.lower()

    def test_cli_duplicates_json(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        kb_a, kb_b, _reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="entity")

        result = runner.invoke(app, ["duplicates", "-f", "json"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["name"] == "redis"

    def test_cli_no_duplicates(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        result = runner.invoke(app, ["duplicates"])
        assert result.exit_code == 0
        assert "No duplicate" in result.output

    def test_specific_kbs_filter(self, three_kbs: tuple[Path, Path, Path, Registry]) -> None:
        kb_a, kb_b, kb_c, reg = three_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="entity")
        _write_entity(kb_c, "Redis", page_type="entity")

        # Only check alpha & beta
        dups = detect_duplicates(reg, kb_names=["alpha", "beta"])
        assert len(dups) == 1
        kb_names = {o.kb_name for o in dups[0].occurrences}
        assert "gamma" not in kb_names


# ══════════════════════════════════════════════════════════════
# 11.6 — Shared vs. private scoping
# ══════════════════════════════════════════════════════════════


class TestScopeFiltering:
    def test_default_scope_is_shared(self) -> None:
        meta = default_frontmatter("Test Page")
        assert meta["scope"] == "shared"

    def test_private_scope(self) -> None:
        meta = default_frontmatter("Secret Page", scope="private")
        assert meta["scope"] == "private"

    def test_private_excluded_from_federated(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, kb_b, reg = two_kbs
        write_page(
            kb_a / "wiki" / "concepts" / "public-info.md",
            "# Public Info\n\nShared knowledge about databases.\n",
            default_frontmatter("Public Info", "concept", scope="shared"),
        )
        write_page(
            kb_b / "wiki" / "concepts" / "private-info.md",
            "# Private Info\n\nSecret knowledge about databases.\n",
            default_frontmatter("Private Info", "concept", scope="private"),
        )

        # Without include_private, private pages excluded
        results = federated_search("databases", reg, mode="bm25", include_private=False)
        titles = {r.page_title for r in results}
        assert "Public Info" in titles
        assert "Private Info" not in titles

    def test_private_included_when_requested(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, kb_b, reg = two_kbs
        write_page(
            kb_a / "wiki" / "concepts" / "public-info.md",
            "# Public Info\n\nShared knowledge about databases.\n",
            default_frontmatter("Public Info", "concept", scope="shared"),
        )
        write_page(
            kb_b / "wiki" / "concepts" / "private-info.md",
            "# Private Info\n\nSecret knowledge about databases.\n",
            default_frontmatter("Private Info", "concept", scope="private"),
        )

        results = federated_search("databases", reg, mode="bm25", include_private=True)
        titles = {r.page_title for r in results}
        assert "Public Info" in titles
        assert "Private Info" in titles

    def test_scope_persisted_in_frontmatter(self, kb_scaffold: Path) -> None:
        page_path = kb_scaffold / "wiki" / "concepts" / "scoped.md"
        write_page(
            page_path,
            "# Scoped\n\nContent.\n",
            default_frontmatter("Scoped", "concept", scope="private"),
        )
        post = frontmatter.load(str(page_path))
        assert post.metadata["scope"] == "private"


# ══════════════════════════════════════════════════════════════
# 11.7 — Cross-KB contradiction detection
# ══════════════════════════════════════════════════════════════


class TestCrossKBContradictions:
    def test_detects_type_mismatch(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, kb_b, reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="concept")

        contradictions = detect_cross_kb_contradictions(reg)
        type_contradictions = [c for c in contradictions if c.field == "type"]
        assert len(type_contradictions) == 1
        assert type_contradictions[0].entity == "redis"
        assert {type_contradictions[0].kb_a, type_contradictions[0].kb_b} == {"alpha", "beta"}

    def test_detects_confidence_mismatch(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, kb_b, reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity", confidence=0.9)
        _write_entity(kb_b, "Redis", page_type="entity", confidence=0.3)

        contradictions = detect_cross_kb_contradictions(reg)
        conf_contradictions = [c for c in contradictions if c.field == "confidence"]
        assert len(conf_contradictions) == 1

    def test_no_contradiction_when_matching(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, kb_b, reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity", confidence=0.8)
        _write_entity(kb_b, "Redis", page_type="entity", confidence=0.8)

        contradictions = detect_cross_kb_contradictions(reg)
        assert len(contradictions) == 0

    def test_no_contradiction_single_kb(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, _kb_b, reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        contradictions = detect_cross_kb_contradictions(reg)
        assert len(contradictions) == 0

    def test_contradiction_three_kbs(self, three_kbs: tuple[Path, Path, Path, Registry]) -> None:
        kb_a, kb_b, kb_c, reg = three_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="concept")
        _write_entity(kb_c, "Redis", page_type="entity")

        contradictions = detect_cross_kb_contradictions(reg)
        # alpha vs beta type mismatch, beta vs gamma type mismatch
        type_contradictions = [c for c in contradictions if c.field == "type"]
        assert len(type_contradictions) >= 2

    def test_cli_cross_contradictions_text(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        kb_a, kb_b, _reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="concept")

        result = runner.invoke(app, ["cross-contradictions"])
        assert result.exit_code == 0
        assert "redis" in result.output.lower()

    def test_cli_cross_contradictions_json(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        kb_a, kb_b, _reg = two_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="concept")

        result = runner.invoke(app, ["cross-contradictions", "-f", "json"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) >= 1
        assert data[0]["field"] == "type"

    def test_cli_no_contradictions(self, two_kbs: tuple[Path, Path, Registry], runner: CliRunner) -> None:
        result = runner.invoke(app, ["cross-contradictions"])
        assert result.exit_code == 0
        assert "No cross-KB contradictions" in result.output

    def test_filter_specific_kbs(self, three_kbs: tuple[Path, Path, Path, Registry]) -> None:
        kb_a, kb_b, kb_c, reg = three_kbs
        _write_entity(kb_a, "Redis", page_type="entity")
        _write_entity(kb_b, "Redis", page_type="entity")
        _write_entity(kb_c, "Redis", page_type="concept")

        # Only check alpha & beta → no contradictions since both are entity
        contradictions = detect_cross_kb_contradictions(reg, kb_names=["alpha", "beta"])
        type_contradictions = [c for c in contradictions if c.field == "type"]
        assert len(type_contradictions) == 0


# ══════════════════════════════════════════════════════════════
# Edge cases and integration
# ══════════════════════════════════════════════════════════════


class TestFederationEdgeCases:
    def test_empty_kbs_no_errors(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        _kb_a, _kb_b, reg = two_kbs
        assert detect_duplicates(reg) == []
        assert detect_cross_kb_contradictions(reg) == []
        assert federated_search("anything", reg, mode="bm25") == []

    def test_missing_kb_path_graceful(self, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="ghost", path="/nonexistent/path"))
        assert detect_duplicates(reg) == []
        assert detect_cross_kb_contradictions(reg) == []
        assert federated_search("anything", reg, mode="bm25") == []

    def test_malformed_page_skipped(self, two_kbs: tuple[Path, Path, Registry]) -> None:
        kb_a, _kb_b, reg = two_kbs
        bad_page = kb_a / "wiki" / "entities" / "bad.md"
        bad_page.parent.mkdir(parents=True, exist_ok=True)
        bad_page.write_text("not valid frontmatter\n---\nbroken")

        # Should not raise
        dups = detect_duplicates(reg)
        assert isinstance(dups, list)
