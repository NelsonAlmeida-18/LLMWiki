"""Tests for lint rules and auto-fix (Phase 7)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import TYPE_CHECKING

import frontmatter
import pytest

if TYPE_CHECKING:
    from pathlib import Path

    from typer.testing import CliRunner

from llmwiki.cli import app
from llmwiki.config import KBEntry, Registry
from llmwiki.graph import add_relationship
from llmwiki.lint import lint_kb
from llmwiki.wiki import default_frontmatter, write_page

# ── Fixtures ────────────────────────────────────────────────


@pytest.fixture()
def lint_kb_path(kb_scaffold: Path) -> Path:
    """KB with pages exhibiting various lint issues."""
    wiki = kb_scaffold / "wiki"

    # Good page — fully linked, valid frontmatter
    good_meta = default_frontmatter("Good Page", "concept", confidence=0.8)
    write_page(
        wiki / "concepts" / "good.md",
        "# Good Page\n\nWell-structured content.\n",
        good_meta,
    )

    # Orphan — no links to/from
    orphan_meta = default_frontmatter("Orphan", "concept", confidence=0.5)
    write_page(
        wiki / "concepts" / "orphan.md",
        "# Orphan\n\nIsolated page.\n",
        orphan_meta,
    )

    # Page with broken wikilink
    broken_meta = default_frontmatter("Broken Links", "concept", confidence=0.6)
    write_page(
        wiki / "concepts" / "broken.md",
        "# Broken Links\n\nSee [[nonexistent-page]] and [[also-missing|Also]].\n",
        broken_meta,
    )

    # Page with stale confidence (old date)
    stale_meta = default_frontmatter("Stale Page", "concept", confidence=0.4)
    stale_meta["updated"] = (date.today() - timedelta(days=365)).isoformat()
    write_page(
        wiki / "concepts" / "stale.md",
        "# Stale\n\nOld content.\n",
        stale_meta,
    )

    # Page with missing frontmatter fields
    write_page(
        wiki / "concepts" / "incomplete.md",
        "# Incomplete\n\nMissing fields.\n",
        {"title": "Incomplete"},  # missing type, confidence, created, updated
    )

    # Page with invalid type
    invalid_type_meta = default_frontmatter("Bad Type", "concept", confidence=0.5)
    invalid_type_meta["type"] = "nonsense"
    write_page(
        wiki / "concepts" / "bad-type.md",
        "# Bad Type\n",
        invalid_type_meta,
    )

    # Page with out-of-range confidence
    bad_conf_meta = default_frontmatter("Bad Conf", "concept", confidence=0.5)
    bad_conf_meta["confidence"] = 1.5
    write_page(
        wiki / "concepts" / "bad-conf.md",
        "# Bad Conf\n",
        bad_conf_meta,
    )

    # Source page with linked entity (for cross-ref test)
    src_meta = default_frontmatter("Test Source", "source", confidence=0.7)
    write_page(
        wiki / "sources" / "test-source.md",
        "# Test Source\n\n- [[entities/linked-entity|Linked]]\n",
        src_meta,
    )

    # Entity page that doesn't link back to source
    ent_meta = default_frontmatter("Linked Entity", "entity", confidence=0.6)
    write_page(
        wiki / "entities" / "linked-entity.md",
        "# Linked Entity\n\nNo back-reference.\n",
        ent_meta,
    )

    # Link good page so it's not orphaned
    add_relationship(
        wiki / "concepts" / "good.md",
        "wiki/concepts/broken.md",
        "related_to",
        confidence=0.5,
    )

    return kb_scaffold


# ── Rule: orphan ────────────────────────────────────────────


class TestOrphanRule:
    def test_detects_orphan(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_wikilinks=False,
            check_confidence=False,
            check_frontmatter=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        orphan_pages = {i.page for i in report.issues if i.rule == "orphan"}
        assert "wiki/concepts/orphan.md" in orphan_pages

    def test_connected_not_orphan(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_wikilinks=False,
            check_confidence=False,
            check_frontmatter=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        orphan_pages = {i.page for i in report.issues if i.rule == "orphan"}
        assert "wiki/concepts/good.md" not in orphan_pages


# ── Rule: broken-wikilink ───────────────────────────────────


class TestBrokenWiklinks:
    def test_detects_broken(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_confidence=False,
            check_frontmatter=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        broken = [i for i in report.issues if i.rule == "broken-wikilink"]
        targets = {i.message for i in broken}
        assert any("nonexistent-page" in m for m in targets)
        assert any("also-missing" in m for m in targets)

    def test_broken_is_error(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_confidence=False,
            check_frontmatter=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        broken = [i for i in report.issues if i.rule == "broken-wikilink"]
        assert all(i.severity == "error" for i in broken)

    def test_broken_is_fixable(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_confidence=False,
            check_frontmatter=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        broken = [i for i in report.issues if i.rule == "broken-wikilink"]
        assert all(i.fixable for i in broken)


# ── Rule: stale-confidence ──────────────────────────────────


class TestStaleConfidence:
    def test_detects_stale(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_frontmatter=False,
            check_contradictions=False,
            check_cross_refs=False,
            stale_threshold=0.3,
        )
        stale = [i for i in report.issues if i.rule == "stale-confidence"]
        stale_pages = {i.page for i in stale}
        assert "wiki/concepts/stale.md" in stale_pages

    def test_fresh_not_stale(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_frontmatter=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        stale_pages = {i.page for i in report.issues if i.rule == "stale-confidence"}
        assert "wiki/concepts/good.md" not in stale_pages


# ── Rule: missing-field ─────────────────────────────────────


class TestMissingField:
    def test_detects_missing_fields(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_confidence=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        missing = [i for i in report.issues if i.rule == "missing-field"]
        assert len(missing) >= 1
        pages = {i.page for i in missing}
        assert "wiki/concepts/incomplete.md" in pages

    def test_missing_field_is_fixable(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_confidence=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        missing = [i for i in report.issues if i.rule == "missing-field"]
        assert all(i.fixable for i in missing)


# ── Rule: invalid-type ──────────────────────────────────────


class TestInvalidType:
    def test_detects_invalid_type(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_confidence=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        invalid = [i for i in report.issues if i.rule == "invalid-type"]
        assert any("nonsense" in i.message for i in invalid)


# ── Rule: invalid-confidence ────────────────────────────────


class TestInvalidConfidence:
    def test_detects_out_of_range(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_confidence=False,
            check_contradictions=False,
            check_cross_refs=False,
        )
        invalid = [i for i in report.issues if i.rule == "invalid-confidence"]
        assert len(invalid) >= 1
        assert any(i.page == "wiki/concepts/bad-conf.md" for i in invalid)


# ── Rule: unresolved-contradiction ──────────────────────────


class TestContradictions:
    def test_detects_contradiction_edge(self, lint_kb_path: Path) -> None:
        # Add a contradicts edge
        wiki = lint_kb_path / "wiki"
        add_relationship(
            wiki / "concepts" / "good.md",
            "wiki/concepts/stale.md",
            "contradicts",
            confidence=0.7,
        )
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_confidence=False,
            check_frontmatter=False,
            check_cross_refs=False,
        )
        contra = [i for i in report.issues if i.rule == "unresolved-contradiction"]
        assert len(contra) >= 1

    def test_no_contradictions_when_clean(self, kb_scaffold: Path) -> None:
        meta = default_frontmatter("Clean", "concept", confidence=0.5)
        write_page(kb_scaffold / "wiki" / "concepts" / "clean.md", "# Clean\n", meta)
        report = lint_kb(
            kb_scaffold,
            check_orphans=False,
            check_wikilinks=False,
            check_confidence=False,
            check_frontmatter=False,
            check_cross_refs=False,
        )
        assert not any(i.rule == "unresolved-contradiction" for i in report.issues)


# ── Rule: missing-cross-ref ─────────────────────────────────


class TestMissingCrossRef:
    def test_detects_missing_backref(self, lint_kb_path: Path) -> None:
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_confidence=False,
            check_frontmatter=False,
            check_contradictions=False,
        )
        cross = [i for i in report.issues if i.rule == "missing-cross-ref"]
        assert len(cross) >= 1
        assert any("linked-entity" in i.page for i in cross)


# ── Auto-fix mode ──────────────────────────────────────────


class TestAutoFix:
    def test_fix_broken_wikilink(self, lint_kb_path: Path) -> None:
        """--fix should remove broken wikilinks, keeping display text."""
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_confidence=False,
            check_frontmatter=False,
            check_contradictions=False,
            check_cross_refs=False,
            fix=True,
        )
        assert report.fixes_applied >= 1
        # Verify the broken link is gone from the file
        post = frontmatter.load(str(lint_kb_path / "wiki" / "concepts" / "broken.md"))
        assert "[[nonexistent-page]]" not in post.content
        # The alias text should remain
        assert "Also" in post.content

    def test_fix_missing_field(self, lint_kb_path: Path) -> None:
        """--fix should fill in missing frontmatter fields."""
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_confidence=False,
            check_contradictions=False,
            check_cross_refs=False,
            fix=True,
        )
        assert report.fixes_applied >= 1
        # Verify the fields are now present
        post = frontmatter.load(str(lint_kb_path / "wiki" / "concepts" / "incomplete.md"))
        assert "type" in post.metadata
        assert "confidence" in post.metadata

    def test_fix_missing_cross_ref(self, lint_kb_path: Path) -> None:
        """--fix should add back-reference wikilinks."""
        report = lint_kb(
            lint_kb_path,
            check_orphans=False,
            check_wikilinks=False,
            check_confidence=False,
            check_frontmatter=False,
            check_contradictions=False,
            fix=True,
        )
        fixed_cross = [i for i in report.issues if i.rule == "missing-cross-ref" and i.fixable]
        if fixed_cross:
            assert report.fixes_applied >= 1
            post = frontmatter.load(str(lint_kb_path / "wiki" / "entities" / "linked-entity.md"))
            assert "sources" in post.content.lower() or "test-source" in post.content.lower()

    def test_fix_doesnt_touch_unfixable(self, lint_kb_path: Path) -> None:
        """Auto-fix should not modify issues that aren't fixable."""
        report = lint_kb(lint_kb_path, fix=True)
        orphan_issues = [i for i in report.issues if i.rule == "orphan"]
        assert all(not i.fixable for i in orphan_issues)


# ── Full lint run ───────────────────────────────────────────


class TestFullLint:
    def test_empty_kb(self, kb_scaffold: Path) -> None:
        report = lint_kb(kb_scaffold)
        assert report.pages_checked == 0
        assert len(report.issues) == 0

    def test_counts(self, lint_kb_path: Path) -> None:
        report = lint_kb(lint_kb_path)
        assert report.pages_checked > 0
        assert report.error_count + report.warning_count == len(report.issues)
        assert report.fixable_count >= 0

    def test_all_rules_fire(self, lint_kb_path: Path) -> None:
        """Verify the fixture vault triggers all expected rules."""
        # Add a contradiction edge for the test
        add_relationship(
            lint_kb_path / "wiki" / "concepts" / "good.md",
            "wiki/concepts/stale.md",
            "contradicts",
            confidence=0.7,
        )
        report = lint_kb(lint_kb_path)
        rules_found = {i.rule for i in report.issues}
        assert "orphan" in rules_found
        assert "broken-wikilink" in rules_found
        assert "stale-confidence" in rules_found
        assert "missing-field" in rules_found
        assert "unresolved-contradiction" in rules_found


# ── CLI integration ─────────────────────────────────────────


class TestCLILint:
    def test_lint_text_output(self, lint_kb_path: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(lint_kb_path), description="test"))
        result = runner.invoke(app, ["lint", "--kb", "test-kb"])
        assert result.exit_code == 0
        assert "Lint:" in result.output or "no issues" in result.output

    def test_lint_json_output(self, lint_kb_path: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(lint_kb_path), description="test"))
        result = runner.invoke(app, ["lint", "--kb", "test-kb", "--format", "json"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "pages_checked" in data
        assert "issues" in data
        assert "fixes_applied" in data
        assert all("fixable" in i for i in data["issues"])

    def test_lint_fix_flag(self, lint_kb_path: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(lint_kb_path), description="test"))
        result = runner.invoke(app, ["lint", "--kb", "test-kb", "--fix"])
        assert result.exit_code == 0
        assert "fix" in result.output.lower() or "no issues" in result.output.lower()

    def test_lint_fix_json(self, lint_kb_path: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(lint_kb_path), description="test"))
        result = runner.invoke(app, ["lint", "--kb", "test-kb", "--fix", "--format", "json"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["fixes_applied"] >= 1

    def test_fixable_hint_without_fix(self, lint_kb_path: Path, runner: CliRunner, isolated_registry: Path) -> None:
        reg = Registry(registry_path=isolated_registry)
        reg.add(KBEntry(name="test-kb", path=str(lint_kb_path), description="test"))
        result = runner.invoke(app, ["lint", "--kb", "test-kb"])
        assert result.exit_code == 0
        assert "auto-fixable" in result.output or "fix" in result.output.lower()
