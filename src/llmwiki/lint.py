"""Wiki health checks and auto-repair."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import frontmatter

from llmwiki.graph import (
    RELATIONSHIP_TYPES,
    build_graph,
    compute_effective_confidence,
)
from llmwiki.wiki import (
    default_frontmatter,
    parse_wikilinks,
    resolve_wikilink,
    update_frontmatter,
)

# Fields every wiki page should have
_REQUIRED_FIELDS = {"title", "type", "confidence", "created", "updated"}
_VALID_PAGE_TYPES = {"concept", "entity", "source", "exploration", "comparison"}


@dataclass
class LintIssue:
    """A single lint finding."""

    page: str  # relative path from KB root
    rule: str  # e.g. "orphan", "broken-wikilink", "stale-confidence"
    message: str
    severity: str = "warning"  # "warning" or "error"
    fixable: bool = False  # whether auto-fix can resolve this


@dataclass
class LintReport:
    """Aggregated lint results for a KB."""

    issues: list[LintIssue] = field(default_factory=list)
    pages_checked: int = 0
    fixes_applied: int = 0

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "warning")

    @property
    def fixable_count(self) -> int:
        return sum(1 for i in self.issues if i.fixable)


# ── Individual lint rules ───────────────────────────────────


def _check_orphans(kb_path: Path, all_pages: set[str], report: LintReport) -> None:
    """Flag pages with no incoming or outgoing relationships."""
    graph = build_graph(kb_path)
    for page in sorted(graph.orphans(all_pages)):
        report.issues.append(
            LintIssue(
                page=page,
                rule="orphan",
                message="Page has no incoming or outgoing relationships",
                severity="warning",
            )
        )


def _check_wikilinks(kb_path: Path, page_files: list[Path], report: LintReport) -> None:
    """Flag wikilinks that don't resolve to any page."""
    wiki_dir = kb_path / "wiki"
    for md_file in page_files:
        page_rel = str(md_file.relative_to(kb_path))
        try:
            post = frontmatter.load(str(md_file))
        except Exception:  # noqa: S112 — skip malformed files
            continue
        for target, _alias in parse_wikilinks(post.content):
            resolved = resolve_wikilink(target, wiki_dir)
            if resolved is None:
                report.issues.append(
                    LintIssue(
                        page=page_rel,
                        rule="broken-wikilink",
                        message=f"Wikilink [[{target}]] does not resolve to any page",
                        severity="error",
                        fixable=True,
                    )
                )


def _check_confidence(
    kb_path: Path,
    page_files: list[Path],
    report: LintReport,
    stale_threshold: float,
) -> None:
    """Flag pages whose effective confidence has decayed below the threshold."""
    for md_file in page_files:
        page_rel = str(md_file.relative_to(kb_path))
        try:
            post = frontmatter.load(str(md_file))
        except Exception:  # noqa: S112 — skip malformed files
            continue
        confidence = float(post.metadata.get("confidence", 0.5))
        updated = str(post.metadata.get("updated", ""))
        if not updated:
            continue
        effective = compute_effective_confidence(confidence, updated)
        if effective < stale_threshold:
            report.issues.append(
                LintIssue(
                    page=page_rel,
                    rule="stale-confidence",
                    message=f"Effective confidence {effective:.2f} (stored {confidence:.2f}) below threshold {stale_threshold}",
                    severity="warning",
                )
            )


def _check_frontmatter(kb_path: Path, page_files: list[Path], report: LintReport) -> None:
    """Flag pages with missing or invalid frontmatter fields."""
    for md_file in page_files:
        page_rel = str(md_file.relative_to(kb_path))
        try:
            post = frontmatter.load(str(md_file))
        except Exception:
            report.issues.append(
                LintIssue(
                    page=page_rel,
                    rule="invalid-frontmatter",
                    message="Failed to parse YAML frontmatter",
                    severity="error",
                )
            )
            continue

        meta = post.metadata
        # Missing required fields
        for field_name in _REQUIRED_FIELDS:
            if field_name not in meta or meta[field_name] in (None, ""):
                report.issues.append(
                    LintIssue(
                        page=page_rel,
                        rule="missing-field",
                        message=f"Required frontmatter field '{field_name}' is missing or empty",
                        severity="error",
                        fixable=True,
                    )
                )

        # Invalid page type
        page_type = str(meta.get("type", ""))
        if page_type and page_type not in _VALID_PAGE_TYPES:
            report.issues.append(
                LintIssue(
                    page=page_rel,
                    rule="invalid-type",
                    message=f"Page type '{page_type}' is not valid. Expected one of: {sorted(_VALID_PAGE_TYPES)}",
                    severity="warning",
                )
            )

        # Confidence out of range
        try:
            conf = float(meta.get("confidence", 0.5))
            if not 0.0 <= conf <= 1.0:
                report.issues.append(
                    LintIssue(
                        page=page_rel,
                        rule="invalid-confidence",
                        message=f"Confidence {conf} is outside valid range [0.0, 1.0]",
                        severity="error",
                    )
                )
        except (TypeError, ValueError):
            report.issues.append(
                LintIssue(
                    page=page_rel,
                    rule="invalid-confidence",
                    message=f"Confidence value '{meta.get('confidence')}' is not a number",
                    severity="error",
                )
            )

        # Invalid relationship types
        for rel in meta.get("relationships", []):
            if isinstance(rel, dict):
                rel_type = str(rel.get("type", ""))
                if rel_type and rel_type not in RELATIONSHIP_TYPES:
                    report.issues.append(
                        LintIssue(
                            page=page_rel,
                            rule="invalid-relationship-type",
                            message=f"Relationship type '{rel_type}' is not valid. Expected one of: {sorted(RELATIONSHIP_TYPES)}",
                            severity="warning",
                        )
                    )


def _check_contradictions(kb_path: Path, page_files: list[Path], report: LintReport) -> None:
    """Flag pages involved in unresolved contradictions.

    Checks for 'contradicts' edges in the graph and reports both sides.
    """
    graph = build_graph(kb_path)
    seen_pairs: set[tuple[str, str]] = set()

    for edge in graph.edges:
        if edge.rel_type != "contradicts":
            continue
        pair = (min(edge.source, edge.target), max(edge.source, edge.target))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        report.issues.append(
            LintIssue(
                page=edge.source,
                rule="unresolved-contradiction",
                message=f"Contradicts {edge.target} (confidence: {edge.confidence:.2f})",
                severity="warning",
            )
        )


def _check_missing_cross_refs(kb_path: Path, page_files: list[Path], report: LintReport) -> None:
    """Flag source pages that reference items which don't link back."""
    graph = build_graph(kb_path)
    for md_file in page_files:
        page_rel = str(md_file.relative_to(kb_path))
        # Only check source pages for cross-ref completeness
        if "/sources/" not in page_rel:
            continue
        outgoing_targets = {e.target for e in graph.outgoing(page_rel)}
        for target in outgoing_targets:
            incoming_sources = {e.source for e in graph.incoming(target) if e.source != page_rel}
            back_refs = {e.target for e in graph.outgoing(target)}
            if page_rel not in back_refs and page_rel not in incoming_sources:
                report.issues.append(
                    LintIssue(
                        page=target,
                        rule="missing-cross-ref",
                        message=f"Referenced by {page_rel} but does not link back",
                        severity="warning",
                        fixable=True,
                    )
                )


# ── Auto-fix implementations ───────────────────────────────


def _fix_broken_wikilink(kb_path: Path, issue: LintIssue) -> bool:
    """Remove broken wikilinks from page content."""
    page_path = kb_path / issue.page
    if not page_path.exists():
        return False
    # Extract the target from the message
    match = re.search(r"\[\[(.+?)\]\]", issue.message)
    if not match:
        return False
    target = match.group(1)
    try:
        post = frontmatter.load(str(page_path))
        # Remove the broken wikilink, keeping the display text if any
        pattern = re.compile(r"\[\[" + re.escape(target) + r"(?:\|([^\]]+))?\]\]")
        new_content = pattern.sub(lambda m: m.group(1) or target, post.content)
        if new_content != post.content:
            post.content = new_content
            page_path.write_text(frontmatter.dumps(post))
            return True
    except Exception:  # noqa: S110 — auto-fix is best-effort
        pass
    return False


def _fix_missing_field(kb_path: Path, issue: LintIssue) -> bool:
    """Fill in missing frontmatter fields with sensible defaults."""
    page_path = kb_path / issue.page
    if not page_path.exists():
        return False
    match = re.search(r"'(\w+)'", issue.message)
    if not match:
        return False
    field_name = match.group(1)
    defaults = default_frontmatter(page_path.stem.replace("-", " ").title())
    if field_name not in defaults:
        return False
    try:
        update_frontmatter(page_path, {field_name: defaults[field_name]})
        return True
    except Exception:
        return False


def _fix_missing_cross_ref(kb_path: Path, issue: LintIssue) -> bool:
    """Add a back-reference wikilink for missing cross-refs."""
    page_path = kb_path / issue.page
    if not page_path.exists():
        return False
    # Extract source page from message
    match = re.search(r"Referenced by (.+?) but", issue.message)
    if not match:
        return False
    source_rel = match.group(1)
    source_stem = Path(source_rel).stem
    source_dir = Path(source_rel).parent.name
    try:
        post = frontmatter.load(str(page_path))
        # Check if back-link already exists
        existing = {t for t, _ in parse_wikilinks(post.content)}
        wikilink_target = f"{source_dir}/{source_stem}"
        if wikilink_target in existing or source_stem in existing:
            return False
        # Append to Sources section or end of content
        back_link = f"\n- [[{wikilink_target}|{source_stem.replace('-', ' ').title()}]]"
        if "## Sources" in post.content:
            post.content = post.content.replace("## Sources", "## Sources" + back_link, 1)
        else:
            post.content = post.content.rstrip() + f"\n\n## Sources\n{back_link}\n"
        post.metadata["updated"] = date.today().isoformat()
        page_path.write_text(frontmatter.dumps(post))
        return True
    except Exception:
        return False


_FIXERS: dict[str, object] = {
    "broken-wikilink": _fix_broken_wikilink,
    "missing-field": _fix_missing_field,
    "missing-cross-ref": _fix_missing_cross_ref,
}


def apply_fixes(kb_path: Path, report: LintReport) -> int:
    """Apply auto-fixes for all fixable issues. Returns count of fixes applied."""
    fixed = 0
    for issue in report.issues:
        if not issue.fixable:
            continue
        fixer = _FIXERS.get(issue.rule)
        if fixer and fixer(kb_path, issue):  # type: ignore[operator]
            fixed += 1
    report.fixes_applied = fixed
    return fixed


# ── Main entry point ────────────────────────────────────────


def lint_kb(
    kb_path: Path,
    *,
    check_orphans: bool = True,
    check_wikilinks: bool = True,
    check_confidence: bool = True,
    check_frontmatter: bool = True,
    check_contradictions: bool = True,
    check_cross_refs: bool = True,
    stale_threshold: float = 0.3,
    fix: bool = False,
) -> LintReport:
    """Run all lint checks on a knowledge base.

    Args:
        kb_path: Path to the knowledge base root.
        check_orphans: Check for pages with no graph edges.
        check_wikilinks: Check for broken wikilinks.
        check_confidence: Check for stale confidence scores.
        check_frontmatter: Check for missing/invalid frontmatter fields.
        check_contradictions: Check for unresolved contradictions.
        check_cross_refs: Check for missing back-references from source pages.
        stale_threshold: Effective confidence below this is flagged.
        fix: Apply auto-fixes for fixable issues.
    """
    report = LintReport()
    wiki_dir = kb_path / "wiki"
    if not wiki_dir.exists():
        return report

    all_pages: set[str] = set()
    page_files: list[Path] = []

    for md_file in sorted(wiki_dir.rglob("*.md")):
        if md_file.name == "index.md":
            continue
        page_rel = str(md_file.relative_to(kb_path))
        all_pages.add(page_rel)
        page_files.append(md_file)

    report.pages_checked = len(all_pages)

    if check_orphans:
        _check_orphans(kb_path, all_pages, report)
    if check_wikilinks:
        _check_wikilinks(kb_path, page_files, report)
    if check_confidence:
        _check_confidence(kb_path, page_files, report, stale_threshold)
    if check_frontmatter:
        _check_frontmatter(kb_path, page_files, report)
    if check_contradictions:
        _check_contradictions(kb_path, page_files, report)
    if check_cross_refs:
        _check_missing_cross_refs(kb_path, page_files, report)

    if fix:
        apply_fixes(kb_path, report)

    return report
