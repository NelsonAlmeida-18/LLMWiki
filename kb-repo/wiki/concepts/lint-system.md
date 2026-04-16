---
confidence: 0.9
created: '2026-04-15'
tags:
- architecture
- lint
- health-checks
- phase-7
- phase-10
- auto-fix
title: Lint System
type: concept
updated: '2026-04-15'
---

# Lint System

Wiki health checks and auto-repair for knowledge base quality maintenance.

## Why Phase 7 Was Deferred

Phase 7 was originally planned to come after Phase 3 (wiki I/O), but the most valuable lint rules required infrastructure that didn't exist yet:

- **Orphan detection** needed the knowledge graph (Phase 10) to identify disconnected pages
- **Stale confidence** needed the decay model from Phase 10's confidence lifecycle
- **Cross-ref checks** needed typed relationships and graph traversal
- **Contradiction detection** needed the `contradicts` edge type from Phase 10

Implementing lint before Phase 10 would have meant either a trivial broken-wikilink-only checker or prematurely building graph features. The three core rules (orphan, broken-wikilink, stale-confidence) were first implemented as part of Phase 10. Phase 7 was then completed afterwards, adding frontmatter validation, contradiction detection, missing cross-ref checks, auto-fix mode, and a dedicated test suite.

## Module

`src/llmwiki/lint.py` — `lint_kb()` returns `LintReport` containing `LintIssue` objects.

## Lint Rules (8)

| Rule | Severity | Fixable | Description |
|------|----------|---------|-------------|
| `orphan` | warning | no | Page has no incoming or outgoing graph edges |
| `broken-wikilink` | error | yes | `[[target]]` doesn't resolve to any file |
| `stale-confidence` | warning | no | Effective confidence (after time decay) below threshold |
| `missing-field` | error | yes | Required frontmatter field missing or empty |
| `invalid-type` | warning | no | Page type not in {concept, entity, source, exploration, comparison} |
| `invalid-confidence` | error | no | Confidence value outside [0.0, 1.0] or not a number |
| `invalid-relationship-type` | warning | no | Relationship type not in RELATIONSHIP_TYPES |
| `unresolved-contradiction` | warning | no | Page has `contradicts` edges in the graph |
| `missing-cross-ref` | warning | yes | Source references a page that doesn't link back |

Required frontmatter fields: `title`, `type`, `confidence`, `created`, `updated`.

## Auto-Fix Mode

Three fixers activated via `lint_kb(..., fix=True)` or `llmwiki lint --fix`:

1. **broken-wikilink**: Replaces `[[broken|Display]]` with `Display` (keeps alias text) or `[[broken]]` with `broken`
2. **missing-field**: Fills missing fields from `default_frontmatter()` defaults
3. **missing-cross-ref**: Appends a back-reference wikilink under a `## Sources` section

## API

```python
report = lint_kb(
    kb_path,
    check_orphans=True,
    check_wikilinks=True,
    check_confidence=True,
    check_frontmatter=True,
    check_contradictions=True,
    check_cross_refs=True,
    stale_threshold=0.3,
    fix=False,
)
# report.pages_checked, report.error_count, report.warning_count
# report.fixable_count, report.fixes_applied
```

## CLI

```bash
llmwiki lint --kb <name>                # text report
llmwiki lint --kb <name> --format json  # JSON output
llmwiki lint --kb <name> --fix          # apply safe auto-fixes
```

## Tests

`tests/test_lint.py` — 26 tests covering each rule individually, auto-fix mode, full lint runs, and CLI integration (text, JSON, --fix flag).
