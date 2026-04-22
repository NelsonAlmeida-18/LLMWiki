# LLMWiki — Development Plan

## Status

The repo has been reset to a clean slate. Previous scaffolding (pyproject.toml, CI/CD, pre-commit, Makefile, stub modules) and gh-aw agentic workflows exist in git history but were removed from `main`. The full architecture spec is preserved in the git history (`aece3a7:README.md`).

---

## Phase 1 — Project Foundation

Re-establish the project skeleton with lessons learned from the first pass.

- [X] **1.1** Restore/rewrite `README.md` with the architecture spec
- [X] **1.2** Restore `.context/` reference docs (LLMWiki.md, LLMWiki2.md)
- [X] **1.3** Create `pyproject.toml` — dependencies, build config, ruff/mypy/pytest settings
- [X] **1.4** Create `Makefile` — setup, install, dev, lint, format, type-check, test, clean
- [X] **1.5** Create `.pre-commit-config.yaml` — ruff, mypy, bandit, conventional-commits
- [X] **1.6** Create `.gitignore` (Python-standard)
- [X] **1.7** Initialize `src/llmwiki/__init__.py` and `py.typed`
- [X] **1.8** Run `uv sync` and verify `make check` passes

---

## Phase 2 — Config & KB Registry

The foundation layer that every other module depends on.

- [X] **2.1** `config.py` — `~/.llmwiki/registry.yaml` read/write, KB dataclass, registry CRUD
- [X] **2.2** `kb.py` — KB directory scaffold creation (`raw/`, `wiki/`, `sessions/`, `.vector/`, `.schema.md`, `index.md`, `log.md`, `.llmwiki.yaml`, `.obsidian/`)
- [X] **2.3** CLI: `llmwiki kb create`, `kb list`, `kb delete`, `kb link`, `kb info`
- [X] **2.4** KB routing logic — workspace match → explicit `--kb` → interactive selection
- [X] **2.5** Tests: registry CRUD, KB creation, workspace routing

---

## Phase 3 — Wiki Page I/O

Read/write Obsidian-compatible markdown with YAML frontmatter.

- [X] **3.1** `wiki.py` — page CRUD: read, write, update frontmatter, resolve wikilinks
- [X] **3.2** Frontmatter schema: type, tags, confidence, created/updated, sources, supersedes
- [X] **3.3** Wikilink parser (Obsidian `[[target|alias]]` format)
- [X] **3.4** `log.md` append-only operation log
- [X] **3.5** `index.md` auto-generation from wiki/ contents
- [X] **3.6** CLI: `llmwiki write`, `llmwiki read`
- [X] **3.7** Tests: page CRUD, frontmatter parsing, wikilink resolution

---

## Phase 4 — Ingest Pipeline

Process source documents into wiki pages.

- [X] **4.1** `ingest.py` — orchestrator: read source → extract entities/concepts → write wiki pages
- [X] **4.2** Source processing: markdown parsing, metadata extraction, chunking
- [X] **4.3** Entity/concept extraction (structured output from source text)
- [X] **4.4** Auto-create entity pages, concept pages, source summary pages
- [X] **4.5** Contradiction detection against existing pages
- [X] **4.6** CLI: `llmwiki ingest <source-path>`
- [X] **4.7** Tests: ingest pipeline end-to-end with fixture docs

---

## Phase 5 — Vector Store & Search

Hybrid RAG: BM25 + vector embeddings with reciprocal rank fusion.

- [X] **5.1** `vectorize.py` — chunker (512-token, overlapping), embedding pipeline (sentence-transformers), ChromaDB upsert
- [X] **5.2** Embedding metadata: source page, section, page type, confidence, last_updated
- [X] **5.3** Auto-embed on ingest and write; full rebuild via `llmwiki vectorize`
- [X] **5.4** `search.py` — BM25 stream (rank-bm25 over wiki pages), vector stream (ChromaDB), reciprocal rank fusion
- [X] **5.5** Search result formatting: snippets, confidence scores, source paths
- [X] **5.6** CLI: `llmwiki search <query> [--top=N]`, `llmwiki vectorize`
- [X] **5.7** Tests: chunking, embedding, BM25 index, search fusion, end-to-end search

---

## Phase 6 — Session Management

Bridge conversations so context persists across Copilot sessions.

- [X] **6.1** `session.py` — start (return `sessions/latest.md`), end (archive current, write new latest), latest (read latest)
- [X] **6.2** Session archive: move latest → `sessions/archive/YYYY-MM-DD-HHMMSS.md`
- [X] **6.3** Memory consolidation: working → episodic on session end
- [X] **6.4** CLI: `llmwiki session start`, `session end --summary "..."`, `session latest`
- [X] **6.5** Tests: session lifecycle, archive rotation

---

## Phase 7 — Lint / Health Checks

Wiki quality maintenance.

> **Why deferred**: Originally planned before the knowledge graph (Phase 10),
> but the most valuable lint rules — orphan detection, graph-based cross-ref
> checks, confidence decay — required the graph infrastructure.  Core structural
> checks (orphans, broken wikilinks, stale confidence) were first implemented as
> part of Phase 10.  Phase 7 was completed afterwards, adding frontmatter
> validation, contradiction detection, missing cross-ref checks, auto-fix mode,
> and a dedicated test suite.

- [X] **7.1** `lint.py` — orphan pages, stale claims, broken wikilinks, missing cross-refs, contradictions, frontmatter validation, invalid types/confidence
- [X] **7.2** Auto-fix mode for safe fixes (broken wikilinks → plain text, missing fields → defaults, missing cross-refs → back-links)
- [X] **7.3** CLI: `llmwiki lint [--fix] [--format json]`
- [X] **7.4** Tests: each lint rule with fixture vaults (`tests/test_lint.py` — 26 tests)

---

## Phase 8 — Copilot Integration

Make Copilot the primary consumer of the CLI.

- [X] **8.1** Write `.github/copilot-instructions.md` — tell Copilot how to use LLMWiki (search before answering, crystallize insights, manage sessions)
- [X] **8.2** JSON output format (`--format=json`) for all CLI commands for structured Copilot parsing
- [X] **8.3** MCP server wrapper — expose LLMWiki as an MCP tool server for direct tool calls instead of shell-out
- [X] **8.4** End-to-end validation: Copilot shell-out → search → write → session flow

---

## Phase 9 — CI/CD & Quality

- [ ] **9.1** Restore `.github/workflows/pr.yml` — lint, type-check, test matrix (3.11/3.12/3.13)
- [ ] **9.2** Restore `.github/workflows/deploy.yml` — build, functional-test, PyPI publish
- [ ] **9.3** Restore gh-aw PR description workflow (fix model config: `GH_AW_MODEL_AGENT_COPILOT` → `gpt-4o-mini`)
- [ ] **9.4** Architecture diagram (`docs/architecture.drawio`)
- [ ] **9.5** Test coverage target: 80%+

---

## Phase 10 — Intra-KB Knowledge Graph

Turn untyped wikilinks into a typed relationship graph with lifecycle semantics.
Depends on: wiki I/O (3), ingest (4), search (5), lint (7).

- [X] **10.1** Extend frontmatter schema with `relationships` field — list of `{target, type, confidence, source, updated}` edges
- [X] **10.2** Define core relationship types: `uses`, `depends_on`, `related_to`, `contradicts`, `supersedes`, `caused`, `fixed`
- [X] **10.3** `graph.py` — in-memory graph built from frontmatter `relationships` + parsed wikilinks; backlink index; adjacency queries
- [X] **10.4** Backlinks CLI: `llmwiki backlinks <page>` — show all pages that link to a given page
- [X] **10.5** Auto-extract typed relationships during ingest — upgrade entity↔source links from untyped wikilinks to typed edges
- [X] **10.6** Populate `supersedes` field — when contradiction detection fires and new content wins, mark old page as superseded
- [X] **10.7** Confidence lifecycle — time-based decay (Ebbinghaus curve), reinforcement on re-confirmation from new sources, access-based refresh
- [X] **10.8** Graph-aware search — 3rd search stream alongside BM25/vector: walk typed edges from seed results to find structurally related pages; fuse via RRF
- [X] **10.9** Enhanced contradiction detection — semantic comparison of page content (not just metadata field divergence)
- [X] **10.10** Lint integration — `llmwiki lint` checks for orphan nodes, broken relationship targets, stale confidence scores, unresolved contradictions
- [X] **10.11** Tests: graph construction, backlink queries, typed edge CRUD, confidence decay/reinforcement, graph search stream, supersession chains

---

## Phase 11 — Cross-KB Federation

Establish relationships between knowledge bases for federated search and cross-referencing.
Depends on: config/registry (2), knowledge graph (10).

- [X] **11.1** Extend `KBEntry` with `related_kbs: list[str]` — named associations between KBs (e.g., project KB → team KB)
- [X] **11.2** CLI: `llmwiki kb relate <kb-a> <kb-b> [--type=...]` and `llmwiki kb unrelate`
- [X] **11.3** Cross-KB wikilink syntax: `[[kb:other-name:page|alias]]` — resolve links across KB boundaries
- [X] **11.4** Federated search: `llmwiki search <query> --kb=all` — iterate all (or related) registered KBs, merge results with KB-source tagging
- [X] **11.5** Cross-KB entity deduplication — detect same entity in multiple KBs, suggest merge or canonical reference
- [X] **11.6** Shared vs. private scoping — tag pages/relationships as `scope: private | shared`; federated search respects scope
- [X] **11.7** Cross-KB contradiction detection — flag conflicting claims across KBs (e.g., team KB says "use Postgres", project KB says "use MySQL")
- [X] **11.8** Tests: KB relationship CRUD, cross-KB wikilink resolution, federated search ranking, scope filtering, cross-KB contradictions

---

## Phase 12 — Re-Integrate Copilot

ReIntegrate with Copilot to superseed and integrate cross kb knowledge

- [X] **12.1** Extend `.github/copilot-instructions.md` — tell Copilot to superseed known information if it is updated, still keep track of it and relate it (if some architectural decision was taken I want to know the previous decision and the new)

---

## Phase 13 — Polish & Packaging

- [ ] **13.1** Add debugging mode with traces of activity
- [ ] **13.2** Add LazyLoading to improve response times
- [ ] 13.2.5 Change session based structure, should keep checkpoints when you feel like it is needed, sessions are not closed in most of the times.
- [ ] **13.3** Add an agent that classifies the question as i.e. session based and enhance retrieval procedure (model could be configured)
- [ ] **13.4** `--verbose` and `--format` global options
- [ ] **13.5** Rich terminal output (tables, progress bars)
- [ ] **13.6** Error messages and help text
- [ ] **13.7** `llmwiki --version` and `llmwiki --help`
- [ ] **13.8** PyPI-ready packaging, `pip install llmwiki` works
- [ ] **13.9** Getting Started guide in README

---

## Dependency Graph

```
Phase 1 (foundation)
  └─→ Phase 2 (config/kb)
        ├─→ Phase 3 (wiki I/O)
        │     ├─→ Phase 4 (ingest)
        │     │     └─→ Phase 5 (search/vectorize)
        │     │           └─→ Phase 10 (knowledge graph)
        │     │                 └─→ Phase 11 (cross-KB federation)
        │     └─→ Phase 7 (lint) ←── Phase 10 (enhances lint)
        └─→ Phase 6 (sessions)
              └─→ Phase 8 (copilot integration)
                    └─→ Phase 9 (CI/CD) → Phase 12 (polish)
```

## Suggested Starting Point

**Phase 1 → Phase 2 → Phase 3.** These three phases are pure Python with no heavy dependencies (no embeddings, no ChromaDB). They establish the core data model and give us a working CLI with `kb` and `write`/`read` commands that can be tested immediately.
