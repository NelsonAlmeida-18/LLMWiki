# Show & Tell: LLMWiki — Persistent Memory for AI Agents

---

## What tool/tech did we explore?

**LLMWiki** — a persistent, compounding knowledge management system that gives AI coding agents (like GitHub Copilot) a **long-term memory**.

Today, AI assistants are stateless. Every conversation starts from zero. Ask Copilot the same question tomorrow and it re-derives everything from scratch. LLMWiki changes that: the AI agent **incrementally builds and maintains a structured wiki** that grows with every conversation, every decision, and every source document you feed it.

Think of it as giving your AI teammate a brain that doesn't reset when the chat window closes.

---

## How does it work?

### The Core Loop

```
You ask a question
    → Agent searches its knowledge base first (not just your code)
    → Agent answers grounded in what it already knows
    → New insights get written back to the wiki immediately
    → Next conversation starts with full context from all previous ones
```

### Key Components

| Component | What it does |
|-----------|-------------|
| **Wiki Pages** | Markdown files with YAML frontmatter — entities, concepts, decisions, explorations. Obsidian-compatible. |
| **Session Continuity** | Session logs bridge conversations. The agent picks up exactly where it left off, even across days. |
| **Hybrid Search** | Three search streams fused together: keyword (BM25), semantic (vector embeddings), and structural (knowledge graph traversal). |
| **Supersession Chains** | Knowledge evolves, never gets deleted. "We used MySQL → switched to Postgres (JSONB support) → moved to CockroachDB (multi-region)." Full audit trail. |
| **Confidence Decay** | Knowledge ages naturally (Ebbinghaus curve). Unreinforced facts lose confidence over time. Re-confirmation boosts it back up. |
| **Cross-KB Federation** | Multiple knowledge bases (one per project/domain), with federated search, entity deduplication, and contradiction detection across all of them. |
| **MCP Integration** | Exposes all operations as tools via Model Context Protocol — zero-config with GitHub Copilot. The agent reads, writes, searches, and manages sessions automatically. |

### Architecture in 10 Seconds

```
┌──────────┐   MCP tools    ┌──────────────┐
│  Copilot │ ◄────────────► │  LLMWiki     │
│  Agent   │                │  (Python)    │
└──────────┘                └──────┬───────┘
                                   │
                    ┌──────────────┼──────────────┐
                    ▼              ▼              ▼
              ┌──────────┐  ┌──────────┐  ┌──────────┐
              │ Wiki     │  │ Sessions │  │ Vector   │
              │ Pages    │  │ & Logs   │  │ Store    │
              └──────────┘  └──────────┘  └──────────┘
                    ▲
                    │  also a valid
                    ▼
              ┌──────────┐
              │ Obsidian │  (browse, graph view, Dataview queries)
              │ Vault    │
              └──────────┘
```

---

## What surprised us?

### 1. The knowledge actually compounds
This isn't theoretical. The KB for this project already has **66 wiki pages** across concepts, entities, explorations, and source summaries—all built **automatically** during normal development conversations. The agent traced decisions, recorded architectural choices, benchmarked VLM models, and built a full debugging log. None of it was manual.

### 2. Supersession chains are a decision log for free
Every time knowledge changes, the old version is preserved with a reason. We didn't set out to build a decision log, but that's exactly what emerged. You can trace the full evolution of any technical decision across the project's lifetime.

### 3. Contradiction detection catches real drift
When new information conflicts with existing knowledge (e.g., a dependency version changed, or an architectural assumption was invalidated), the system flags it automatically. In a multi-team environment, this is huge — it catches the kind of silent drift that causes production incidents.

### 4. Sessions make context recovery effortless
The session with the most observations had **41 entries** from a single working period — covering scraper architecture, COCO annotation pipelines, VLM benchmarking, and Terraform migrations. When the next conversation started, all of that context was instantly available. No "remind me where we left off."

### 5. It's just Markdown
Every KB is a valid Obsidian vault. You can browse the knowledge graph visually, run Dataview queries, or just read the files in any text editor. There's no proprietary format, no lock-in, no database to manage.

---

## How might this apply to CTW?

### For AI-Native Development Teams

| Scenario | Without LLMWiki | With LLMWiki |
|----------|----------------|--------------|
| New team member onboarding | Read scattered docs, Confluence, ask in Slack | Agent already knows the project — architecture, decisions, why things are the way they are |
| "Why did we choose Postgres?" | Dig through old PRs, Slack threads, meeting notes | Agent traces the supersession chain: "MySQL → Postgres (JSONB, 2024-03) → still current, confidence 0.9" |
| Cross-team knowledge | Each team re-discovers what others already solved | Federated search across all team KBs. Entity dedup catches "same library, different opinions" |
| Architectural drift | Nobody notices until production breaks | Contradiction detection flags conflicts between what teams believe vs. what the code shows |
| Long-running projects | Context evaporates between sprints | Session continuity + wiki pages mean the AI agent's understanding only deepens over time |

### Concrete CTW Applications

1. **Per-Product Knowledge Bases** — Each product team gets a KB. Architecture decisions, API contracts, deployment topology, dependency rationale — all living, all searchable, all cross-referenced.

2. **Cross-Product Federation** — Shared infrastructure patterns, common libraries, and organizational standards surfaced across all KBs. "Which teams use Redis? What versions? Any known issues?"

3. **Onboarding Accelerator** — New engineers pair with an AI agent that already understands the codebase, the decisions behind it, and the current state of ongoing work. Not a static wiki — a living one that answers questions with context.

4. **Decision Audit Trail** — Every architectural or technical decision is tracked with supersession chains. Compliance, post-mortems, and knowledge transfer all become trivial.

5. **Continuous Context for AI Coding** — Instead of AI assistants that forget everything between sessions, every Copilot interaction builds on all previous ones. The AI gets better at helping you the more you work with it.

### The Bigger Picture

LLMWiki shifts the paradigm from **"AI that answers questions"** to **"AI that accumulates expertise."** The more a team uses it, the more valuable it becomes. It's compound interest for institutional knowledge.

This isn't replacing documentation — it's making documentation a **side effect of normal work**. Every conversation with the AI agent leaves behind searchable, structured, evolving knowledge.

---

> **Built with:** Python, MCP (Model Context Protocol), ChromaDB, sentence-transformers, BM25, Typer CLI  
> **Compatibility:** GitHub Copilot, Obsidian, any MCP-compatible agent  
> **Status:** Functional with 66 wiki pages, 12 development phases complete, hybrid search + federation operational
