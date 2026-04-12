# LLMWiki

A persistent, compounding knowledge management system built on top of LLM agents. Copilot (or any LLM agent) acts as the librarian — ingesting sources, building wikis, maintaining cross-references, and keeping everything consistent — while you focus on thinking, sourcing, and asking the right questions.

Inspired by [Andrej Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) and extended with patterns from [agentmemory](https://github.com/rohitg00/agentmemory).

> See [architecture diagram](docs/architecture.drawio) for a visual overview.

---

## Problem

- **RAG re-derives every time.** Upload files, ask a question, the LLM finds chunks and answers. Nothing accumulates. Ask again tomorrow and it starts from scratch.
- **Chat history is ephemeral.** Valuable findings, rationale, and analysis vanish when the session ends.
- **Knowledge is scattered.** Notes in one tool, code context in another, conversation insights lost in chat logs.
- **No multi-project separation.** One flat memory for everything, or manual context-switching between domains.

## Solution

LLMWiki compiles knowledge once and keeps it current. Instead of retrieving raw chunks at query time, the LLM **incrementally builds a persistent, interlinked wiki** — summaries, entity pages, concept pages, explorations — that compounds with every source you add and every question you ask.

### Key Properties

- **Copilot-native.** Direct integration with GitHub Copilot. Every conversation automatically stores rationale, findings, and results into the knowledge base.
- **Persistent across sessions.** The wiki IS the state. Session logs bridge conversations — the last session's context is available when a new session starts.
- **Multi-knowledge-base.** Run multiple isolated knowledge bases. Each project, domain, or research thread gets its own KB with automatic routing.
- **Obsidian-compatible.** Every KB is a valid Obsidian vault. Browse with graph view, query with Dataview, clip sources with Web Clipper.
- **RAG-powered retrieval.** Hybrid search (BM25 + vector embeddings + optional graph traversal) for accurate retrieval at scale.
- **CLI interface.** A command-line tool that Copilot shells out to for structured read/write operations on the vault.

---

## Architecture

### Three-Layer Model

```
┌─────────────────────────────────────────────┐
│  Raw Sources (immutable)                     │
│  Articles, papers, transcripts, clippings    │
├─────────────────────────────────────────────┤
│  Wiki (LLM-maintained)                       │
│  Entities, concepts, summaries, explorations │
├─────────────────────────────────────────────┤
│  Schema (co-evolved)                         │
│  Conventions, page types, workflows          │
└─────────────────────────────────────────────┘
```

### System Components

```
┌──────────────┐     shell out      ┌──────────────────┐
│   Copilot    │ ──────────────────> │  LLMWiki CLI     │
│  (VS Code)   │ <────────────────── │  (Python)        │
│              │    JSON / markdown  │                  │
│  • Reads     │                     │  • ingest        │
│    schema    │                     │  • search        │
│  • Reads     │                     │  • write / read  │
│    session   │                     │  • session mgmt  │
│    context   │                     │  • lint          │
│  • Writes    │                     │  • vectorize     │
│    findings  │                     │  • kb management │
└──────┬───────┘                     └────────┬─────────┘
       │                                      │
       │  reads/writes                        │  reads/writes
       ▼                                      ▼
┌─────────────────────────────────────────────────────────┐
│                    Knowledge Base                        │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌────────┐ │
│  │ raw/     │  │ wiki/    │  │sessions/ │  │.vector/│ │
│  │ sources  │  │ pages    │  │ logs     │  │ db     │ │
│  └──────────┘  └──────────┘  └──────────┘  └────────┘ │
│                                                         │
│  .schema.md    index.md    log.md                       │
│                                                         │
│  ══════════ Obsidian Vault ══════════                   │
└─────────────────────────────────────────────────────────┘
```

---

## Knowledge Base Structure

Each knowledge base is a self-contained directory (and Obsidian vault):

```
my-knowledge-base/
├── .schema.md              # Schema: conventions, page types, workflows
├── .obsidian/              # Obsidian config (auto-created)
├── raw/                    # Immutable source documents
│   ├── articles/
│   ├── papers/
│   ├── transcripts/
│   └── assets/             # Downloaded images, PDFs
├── wiki/                   # LLM-generated and maintained pages
│   ├── index.md            # Content catalog (auto-maintained)
│   ├── entities/           # People, projects, libraries, tools
│   ├── concepts/           # Ideas, patterns, principles
│   ├── sources/            # Source summaries with metadata
│   └── explorations/       # Crystallized query results & analyses
├── sessions/               # Session state management
│   ├── latest.md           # Last session summary (read on new session start)
│   └── archive/            # Historical session logs
├── .vector/                # Vector store data (ChromaDB)
│   ├── chroma.sqlite3
│   └── embeddings/
├── log.md                  # Chronological append-only operation log
└── .llmwiki.yaml           # KB-level config (name, tags, description)
```

### YAML Frontmatter Convention

Every wiki page uses YAML frontmatter for structured metadata:

```yaml
---
title: "Redis Caching Architecture"
type: concept                     # entity | concept | source | exploration
tags: [infrastructure, caching]
created: 2026-04-12
updated: 2026-04-12
confidence: 0.85                  # 0.0 – 1.0, decays over time
sources: [raw/articles/redis-deep-dive.md]
supersedes: []                    # pages this replaces
---
```

This enables Obsidian Dataview queries, confidence-based retrieval, and lifecycle management.

---

## Multi-Knowledge-Base Management

### Registry

A central registry at `~/.llmwiki/registry.yaml` tracks all knowledge bases:

```yaml
knowledge_bases:
  - name: project-alpha
    path: /Users/me/vaults/project-alpha
    description: "Backend architecture & decisions"
    workspaces:                    # auto-route by workspace
      - /Users/me/dev/project-alpha
    tags: [work, backend]

  - name: ml-research
    path: /Users/me/vaults/ml-research
    description: "ML papers and experiments"
    workspaces:
      - /Users/me/dev/ml-experiments
    tags: [research, ml]

  - name: personal
    path: /Users/me/vaults/personal
    description: "Goals, health, self-improvement"
    workspaces: []                 # no auto-route; explicit only
    tags: [personal]
```

### Routing Logic

1. **Workspace match.** When Copilot runs inside a workspace, the CLI checks which KB is associated with that workspace path. If found, that KB is used automatically.
2. **Explicit flag.** `--kb=name` overrides workspace routing.
3. **Interactive selection.** If no match and no flag, the CLI prompts for KB selection.
4. **Cross-KB search.** `--kb=all` searches across every registered KB with results tagged by source KB.

---

## Operations

### Ingest

Process a new source document into the wiki:

```bash
llmwiki ingest raw/articles/new-article.md
```

Flow:
1. Read the source document
2. Extract entities, concepts, key claims
3. Write/update wiki pages (entity pages, concept pages, source summary)
4. Update `index.md` and `log.md`
5. Generate embeddings and upsert into vector store
6. Check for contradictions with existing knowledge

### Search (Hybrid RAG)

```bash
llmwiki search "impact of upgrading Redis" --top=10
```

Three-stream hybrid search with reciprocal rank fusion:
- **BM25**: keyword matching via Whoosh/Tantivy index
- **Vector**: semantic similarity via sentence-transformers embeddings (local, no API)
- **Graph** (optional): entity-relationship traversal from matched nodes

Returns ranked results with snippets, confidence scores, and source page paths.

### Query (via Copilot)

Copilot reads the search results, synthesizes an answer, and optionally crystallizes it:

```
User: "What's the impact of upgrading Redis?"
Copilot:
  1. llmwiki search "impact upgrading Redis"
  2. Reads top results
  3. Synthesizes answer with citations
  4. If answer is high-quality → llmwiki write wiki/explorations/redis-upgrade-impact.md
```

### Session Management

```bash
# Start session — returns last session context
llmwiki session start

# End session — archives current, writes new latest
llmwiki session end --summary "Explored Redis upgrade impact. Updated 3 entity pages."

# View last session
llmwiki session latest
```

Session lifecycle:
- **Session start**: CLI returns contents of `sessions/latest.md` so Copilot can restore context.
- **During session**: Copilot writes findings via `llmwiki write` commands.
- **Session end**: Current session is summarized, written to `sessions/latest.md`, previous latest moved to `sessions/archive/YYYY-MM-DD-HHMMSS.md`.

### Lint

```bash
llmwiki lint
```

Health-check the wiki:
- Orphan pages with no inbound links
- Stale claims (low confidence, not accessed recently)
- Missing cross-references
- Contradictions between pages
- Important entities mentioned but lacking their own page
- Broken wikilinks

Auto-fixes what it can; reports the rest.

### KB Management

```bash
llmwiki kb list                              # List all knowledge bases
llmwiki kb create "project-beta" --path=...  # Create new KB
llmwiki kb link --workspace=$PWD             # Link current workspace to KB
llmwiki kb info                              # Show current KB details
```

---

## RAG / Vectorization

### Embedding Pipeline

```
Source/Wiki page
    │
    ▼
┌──────────────┐
│  Chunker     │  Split into ~512 token chunks with overlap
└──────┬───────┘
       ▼
┌──────────────┐
│  Embedder    │  sentence-transformers (all-MiniLM-L6-v2 or similar)
└──────┬───────┘  Runs locally, no API keys needed
       ▼
┌──────────────┐
│  ChromaDB    │  Local vector store per KB
└──────────────┘  Persistent on disk at .vector/
```

### Indexing Strategy

- **On ingest**: new source + generated wiki pages are chunked, embedded, and stored
- **On write**: updated wiki pages are re-embedded
- **On vectorize**: full rebuild of the vector index for a KB
- **Metadata stored with each chunk**: source page, section, page type, confidence, last_updated

### Search Fusion

```
Query → ┬─→ BM25 index      → ranked list A
        ├─→ Vector search    → ranked list B
        └─→ Graph traversal  → ranked list C (optional)
                    │
                    ▼
            Reciprocal Rank Fusion
                    │
                    ▼
            Final ranked results
```

---

## Copilot Integration

### How Copilot Communicates with LLMWiki

Copilot interacts with the system through two channels:

1. **Direct file I/O.** Copilot reads wiki pages, session logs, and the schema directly using its native file tools. Fast, no overhead.

2. **CLI shell-out.** For operations requiring the vector store, search, or structured updates, Copilot runs `llmwiki` commands in the terminal. The CLI returns JSON or markdown that Copilot can parse.

### Copilot Custom Instructions

A `.github/copilot-instructions.md` (or `.copilot-instructions.md`) in the KB workspace tells Copilot how to behave:

```markdown
## LLMWiki Integration

- On session start, run `llmwiki session start` and read the returned context.
- When you discover a new fact, entity, or insight worth persisting, write it to the wiki via `llmwiki write`.
- When answering a question that requires KB context, run `llmwiki search "query"` first.
- When a high-quality answer is produced, crystallize it into an exploration page.
- On session end (if the user says goodbye or the conversation wraps), run `llmwiki session end --summary "..."`.
- Always cite wiki pages when referencing stored knowledge.
- Current KB: auto-detected from workspace. Override with `--kb=name`.
```

### Memory Consolidation Tiers

Information flows through four tiers of increasing permanence:

| Tier | Scope | Lifetime | Example |
|------|-------|----------|---------|
| **Working** | Current session | Session | "User asked about Redis config" |
| **Episodic** | Session summary | Weeks | "Session explored Redis upgrade impact" |
| **Semantic** | Wiki pages | Months–permanent | "Project uses Redis 7.x for caching" |
| **Procedural** | Schema patterns | Permanent | "Always check backwards compat on upgrades" |

The CLI's `session end` promotes working memory → episodic. The `lint` operation promotes episodic → semantic over time. Procedural knowledge is extracted manually or via repeated pattern detection.

---

## Obsidian Integration

### Vault Compatibility

Every KB is a valid Obsidian vault:
- **Wikilinks**: `[[entity/redis]]` links between pages
- **YAML frontmatter**: parsed by Dataview for dynamic tables
- **Tags**: `#concept`, `#entity`, `#source` for filtering
- **Graph view**: visualize the wiki's structure and connectivity
- **Web Clipper**: browser extension to clip articles directly into `raw/`

### Recommended Obsidian Plugins

| Plugin | Purpose |
|--------|---------|
| **Dataview** | Query frontmatter across pages (tables, lists) |
| **Graph View** (core) | Visualize wiki structure |
| **Web Clipper** | Clip articles to `raw/` |
| **Marp Slides** | Generate presentations from wiki content |
| **Git** | Version control the vault |

### CLI for Obsidian (Optional)

The `llmwiki` CLI handles Obsidian-specific formatting:
- Generates proper wikilinks when cross-referencing pages
- Maintains valid YAML frontmatter
- Resolves link targets for renamed/moved pages
- Exports subsets of the wiki as standalone markdown

---

## CLI Reference

```
llmwiki <command> [options]

Knowledge Base:
  kb list                          List all registered knowledge bases
  kb create <name> [--path] [--desc]  Create a new knowledge base
  kb link [--workspace]            Link a workspace to current KB
  kb info                          Show current KB details
  kb delete <name>                 Remove a KB from registry

Content:
  ingest <source-path>             Process a source into the wiki
  write <wiki-path> [--content]    Create or update a wiki page
  read <wiki-path>                 Read a wiki page
  search <query> [--top=N]         Hybrid search across the wiki

Maintenance:
  lint [--fix]                     Health-check the wiki
  vectorize                        Rebuild the vector index

Session:
  session start                    Start session, return last context
  session end [--summary]          End session, archive
  session latest                   View last session summary

Global Options:
  --kb=<name>                      Override KB selection
  --format=json|markdown           Output format (default: markdown)
  --verbose                        Show detailed output
```

---

## Implementation Stack

| Component | Technology | Rationale |
|-----------|-----------|-----------|
| Package manager | uv | Fast, lockfile-based, replaces pip/venv |
| CLI framework | Python + Typer | Simple, Copilot can shell out easily |
| Vector store | ChromaDB | Local, no server, persistent, Python-native |
| Embeddings | sentence-transformers | Local inference, no API keys |
| BM25 search | rank-bm25 | Pure Python, no dependencies |
| Markdown parsing | Python-Markdown + python-frontmatter | Parse/generate YAML frontmatter |
| Wikilink handling | Custom parser | Obsidian-compatible `[[links]]` |
| Config | YAML (PyYAML) | Human-readable, consistent with frontmatter |
| Storage | Filesystem + SQLite (via Chroma) | No external services |
| Linting | Ruff | Lint + format, replaces flake8/black/isort |
| Type checking | Mypy (strict mode) | Catch bugs early, enforced via pre-commit |
| Security scanning | Bandit | OWASP-aware static analysis |
| Pre-commit | pre-commit + conventional-commits | Enforce quality on every commit |

---

## Getting Started

```bash
# Install
pip install llmwiki

# Create your first knowledge base
llmwiki kb create "my-project" --path ~/vaults/my-project --desc "My project wiki"

# Link your workspace
cd ~/dev/my-project
llmwiki kb link --workspace .

# Ingest your first source
llmwiki ingest raw/articles/getting-started.md

# Search
llmwiki search "how does auth work"

# Open ~/vaults/my-project in Obsidian to browse
```

---

## Project Structure (This Repo)

```
LLMWiki/
├── .context/               # Inspiration & reference docs
│   ├── LLMWiki.md          # Karpathy's original LLM Wiki idea
│   └── LLMWiki2.md         # v2 extensions (agentmemory patterns)
├── docs/
│   └── architecture.drawio # System architecture diagram
├── src/
│   └── llmwiki/            # Python package
│       ├── __init__.py
│       ├── cli.py           # CLI entry point (Click/Typer)
│       ├── kb.py            # Knowledge base management
│       ├── ingest.py        # Source ingestion pipeline
│       ├── search.py        # Hybrid search (BM25 + vector + graph)
│       ├── session.py       # Session state management
│       ├── wiki.py          # Wiki page CRUD with Obsidian compat
│       ├── vectorize.py     # Embedding pipeline
│       ├── lint.py          # Wiki health checks
│       └── config.py        # Config & registry management
├── tests/
├── pyproject.toml
└── README.md               # This file
```

---

## References

- [Andrej Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) — the original idea
- [agentmemory](https://github.com/rohitg00/agentmemory) — persistent memory engine for AI agents
- [ChromaDB](https://www.trychroma.com/) — local vector database
- [sentence-transformers](https://www.sbert.net/) — local embedding models
- [Obsidian](https://obsidian.md/) — markdown knowledge base with graph view
- [qmd](https://github.com/tobi/qmd) — local markdown search engine

---
