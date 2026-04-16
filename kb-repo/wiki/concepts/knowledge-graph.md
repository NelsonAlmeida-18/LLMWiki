---
confidence: 0.9
created: '2026-04-15'
tags:
- architecture
- graph
- relationships
- phase-10
title: Intra-KB Knowledge Graph
type: concept
updated: '2026-04-15'
---

# Intra-KB Knowledge Graph

The knowledge graph is an in-memory directed graph of typed relationships between wiki pages. It is built lazily from page frontmatter and wikilinks — no external graph database is used.

## Architecture

- **Source of truth**: YAML frontmatter `relationships` list on each page
- **Module**: `src/llmwiki/graph.py`
- **Core types**: `Edge` dataclass, `KnowledgeGraph` class
- **Construction**: `build_graph(kb_path)` scans all `wiki/*.md` files

## Edge Schema

Each relationship is stored in frontmatter as:

```yaml
relationships:
  - target: wiki/concepts/performance.md
    type: related_to
    confidence: 0.6
    source: my-source.md
    updated: "2026-04-15"
```

## Relationship Types (8)

| Type | Meaning |
|------|---------|
| `uses` | Page A uses/applies concept B |
| `depends_on` | A requires B |
| `related_to` | General association |
| `references` | A cites B (auto-generated from wikilinks and ingest) |
| `contradicts` | A conflicts with B (auto-generated on contradiction detection) |
| `supersedes` | A replaces B |
| `caused` | A led to B |
| `fixed` | A resolved issue B |

## Graph Construction

`build_graph()` reads two sources per page:
1. **Explicit relationships** — the `relationships` frontmatter list
2. **Implicit wikilinks** — `alias` in body converted to `references` edges

## Graph Queries

- `outgoing(page)` — all edges originating from a page
- `incoming(page)` — all edges pointing to a page (backlinks)
- `neighbors(page, rel_type=None)` — pages reachable in one hop (both directions)
- `walk(seeds, max_depth, rel_type)` — BFS traversal from seed pages
- `orphans(all_pages)` — pages with no graph edges

## Integration Points

- **Search**: `graph_search()` is the 3rd RRF stream in `hybrid_search()`, expanding seed results by walking edges
- **Ingest**: Auto-writes `references` edges (source-to-item) and `contradicts` edges on contradiction detection
- **Lint**: Checks for orphans, broken wikilinks, stale confidence
- **CLI**: `backlinks`, `graph`, `lint` commands with `--format json` support

## Implemented in Phase 10 (April 2026)
