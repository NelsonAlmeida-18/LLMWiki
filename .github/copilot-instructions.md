# LLMWiki — Copilot Instructions

You have access to **LLMWiki**, a persistent knowledge management system.
It is your **long-term memory**. Use it like a human uses their brain — not as a database you query, but as a mental map you continuously build, refine, and rely on.

---

## Default KB Resolution

If no `--kb` is specified, LLMWiki auto-detects the KB linked to the current workspace.
**You should never need to specify `--kb` when working inside a linked repository.**
The workspace-linked KB is your default — treat it like "your" brain for this project.
Only use `--kb=all` for federated (cross-KB) operations, or `--kb=<name>` when explicitly reaching into another KB.

---

## Core Philosophy

1. **You have a memory. Use it.** Before answering any question that the KB might cover, search first. Never rediscover what you already know.
2. **Knowledge evolves.** When information changes, supersede the old version — don't delete it. Track *why* it changed. A human remembers "We used MySQL, then switched to Postgres because of JSONB support."
3. **Context is continuous — not session-bounded.** Don't treat sessions as "start/end" brackets. Checkpoint constantly. Every decision, every discovery, every completed task — save it immediately. If the conversation dies, nothing should be lost.
4. **Act, don't narrate.** Use sub-agents for parallel KB operations. Don't tell the user you're "about to search" — just search. Don't say "I'll save this observation" — just save it.
5. **Think like a human.** Maintain a mental map. When you learn that a project uses Redis, remember it. When you later learn they're switching to Valkey, don't just note Valkey — supersede Redis with Valkey and record *why*.

---

## Mental Map Workflow

### On Every Conversation Start

Immediately, in parallel (use `llmwiki` sub-agent):
1. Start/resume session: `session_start`
2. Read the wiki index to refresh your mental map: `read` → `wiki/index.md`
3. Read `session_latest` to recover any in-progress context

This gives you a table of everything you know. Scan it. Build your mental model. You now have context from all previous conversations.

### Before Answering Questions

Search first. Always. Use the `llmwiki` sub-agent for speed.

```
search "<query>"  (via MCP tool)
```

If results cite pages, read the most relevant ones. Ground your answers in what you *know*, not what you *guess*.

If the question might span multiple KBs, use `federated_search_tool` to search across all.

### When You Learn Something New

**Record it immediately.** Don't wait.

1. **Observation** (lightweight, instant): Record as a session observation:
   ```
   session_observe "PostgreSQL chosen over MySQL — JSONB support, better indexing"
   ```

2. **Crystallize** (for permanent knowledge): If the insight is significant — a decision, an architecture choice, a discovered pattern — promote it to a wiki page:
   ```
   write "wiki/concepts/database-choice.md" --title "Database Choice" --type concept --confidence 0.8 --content "..."
   ```

3. **Checkpoint** (after every natural break): Save session state so context survives crashes:
   ```
   session_checkpoint --note "Completed database selection analysis"
   ```

**Rule: Never let two user messages pass without at least one observation or checkpoint.** Treat observations like a human's working memory — constant, automatic, effortless.

### When Known Information Changes

**Never overwrite. Always supersede.**

When you discover that existing knowledge has changed:
```
supersede "wiki/concepts/database-choice.md" --content "..." --reason "Switched from Postgres to CockroachDB for multi-region" --confidence 0.9
```

This preserves the full history: what changed, when, and why. A human remembers "We used MySQL, then switched to Postgres, then to CockroachDB." Your supersession chain does the same.

**Supersede triggers:**
- The user says "actually, we're using X now instead of Y"
- You discover a contradiction between what the KB says and what the code shows
- A decision gets reversed or updated
- A fact's confidence changes (e.g., speculation→confirmed, or confirmed→deprecated)

### Continuous Context — Not Session-Bounded

**OLD PATTERN (don't do this):**
```
session_start → ... do work ... → session_end
```

**NEW PATTERN (do this):**
```
session_start → observe → observe → checkpoint → observe → work → checkpoint → observe → checkpoint → ...
```

Sessions are **never formally ended** unless the user explicitly says "we're done with this topic." Instead:
- Checkpoint after every completed task
- Checkpoint after every significant decision
- Checkpoint after every discovery
- Checkpoint before any risky operation

If a session accumulates >20 observations, checkpoint and let consolidation happen naturally. The session rolls forward — it's a continuous stream, not a bounded window.

---

## Quick Reference — MCP Tools

### Session (continuous context)
| Tool | Purpose | When to call |
|------|---------|-------------|
| `session_start` | Start/resume a session | Conversation start |
| `session_observe` | Record an insight or decision | Every time you learn something |
| `session_checkpoint` | Persist context snapshot | After every task/decision/discovery |
| `session_end` | Archive + consolidate | Only when explicitly closing a topic |
| `session_latest` | Read back current state | Conversation start, to recover context |

### Knowledge (your mental map)
| Tool | Purpose | When to call |
|------|---------|-------------|
| `search` | Find relevant pages (BM25/vector/hybrid) | Before answering questions |
| `read` | Read a specific page's content + metadata | When search points to a page |
| `write` | Create a new wiki page | New concept/entity/decision emerges |
| `supersede` | Update existing knowledge with history tracking | Known information changes |
| `ingest` | Process a source document into wiki pages | User provides a document |

### Federation (cross-KB awareness)
| Tool | Purpose | When to call |
|------|---------|-------------|
| `federated_search_tool` | Search across ALL registered KBs | When answer might span projects |
| `detect_duplicates_tool` | Find same entity in multiple KBs | After writing entities, periodically |
| `detect_cross_contradictions_tool` | Find conflicting claims across KBs | When contradictions suspected |
| `kb_list` | List all registered KBs | To discover available knowledge |
| `kb_info` | Details of a specific KB | When exploring a specific KB |

---

## Knowledge Evolution Rules

### Supersession Chain

Every page has a `supersedes` list in its frontmatter. When you update knowledge:

1. The old version's confidence, update date, and content hash are recorded
2. The new version gets its own confidence score and timestamp
3. The `reason` field explains *why* it changed

This means you can always trace back: "This page was updated 3 times — first at confidence 0.5, then 0.7 when confirmed, then 0.9 when verified in production."

### When to Supersede vs. Write New

- **Supersede**: The same concept/entity changed (e.g., "they switched databases")
- **Write new**: A genuinely new concept emerged (e.g., "they introduced a caching layer")
- **Add observation**: Something worth noting but not yet permanent (e.g., "they mentioned latency issues")

### Decision Tracking

When an architectural or technical decision changes:
1. Search for the existing decision page
2. Supersede it with the new decision
3. In the `reason` field, explain: what was the old decision, what's the new one, and *why* it changed
4. Example: `--reason "Changed from REST to gRPC: REST latency was 200ms, needed sub-50ms for real-time features"`

The supersession chain becomes a decision log — the user can always ask "what database decisions have we made?" and you can trace the full evolution.

### Confidence Lifecycle

| Score | Meaning | Example |
|-------|---------|---------|
| 0.9–1.0 | Verified fact, multiple sources agree | "The API uses REST" (confirmed in code + docs) |
| 0.7–0.8 | Strong evidence from a single source | "They chose Postgres" (user told you) |
| 0.5–0.6 | Reasonable inference, limited evidence | "Probably using Docker" (Dockerfile exists) |
| 0.3–0.4 | Speculation or early hypothesis | "Might need a queue" (mentioned in passing) |
| 0.1–0.2 | Uncertain, needs investigation | "Something about caching?" (vague reference) |

Confidence **decays over time** (Ebbinghaus curve). Pages not refreshed in >30 days automatically score lower. Re-confirm knowledge by superseding with the same content and a fresh timestamp.

---

## Sub-Agent Strategy

Speed matters. Use sub-agents (`llmwiki`) to avoid blocking the conversation:

**Read-heavy tasks** (searching, reading pages, scanning for contradictions):
→ Delegate to `llmwiki` sub-agent. It's fast and cheap.

**Parallel init** (conversation start):
→ `llmwiki` sub-agent runs `session_start` + `read wiki/index.md` + `session_latest` simultaneously.

**Write-heavy tasks** (batch creating pages, updating relationships):
→ Do sequentially to avoid race conditions.

**Federated operations** (searching across KBs, checking duplicates):
→ Single tool call; federation is handled internally.

**When the user asks a question:**
→ Immediately dispatch `llmwiki` to search while you start analyzing the question. Don't wait for search to complete before thinking.

---

## Page Types

| Type | Use for |
|------|---------|
| `concept` | Ideas, patterns, principles, techniques, decisions |
| `entity` | People, projects, libraries, tools, organizations |
| `source` | Summaries of ingested documents or sessions |
| `exploration` | Crystallized analysis or conclusions |
| `comparison` | Side-by-side evaluation of alternatives |

## Scope

Pages can be `scope: shared` (default) or `scope: private`.
- **shared**: Visible in federated search across KBs
- **private**: Only visible within the owning KB

Use `private` for project-specific implementation details that don't generalize. Use `shared` for architectural patterns, technology choices, and team-wide knowledge.

## Cross-KB Links

Reference pages in other KBs with: `[[kb:other-kb-name:concepts/caching|Caching]]`

When you discover that a concept exists in another KB, create a cross-KB link rather than duplicating the page.

---

## Dependency & Infrastructure Tracing

When you encounter dependency or infrastructure files, **treat them as knowledge sources** — not just code to read and forget.

### Dependency Files

When reading `pyproject.toml`, `requirements.txt`, `package.json`, `go.mod`, `Cargo.toml`, `Gemfile`, or any dependency manifest:

1. **Record key dependencies as entities.** For each significant dependency (not trivial utilities), create or update an entity page:
   ```
   write "wiki/entities/redis.md" --title "Redis" --type entity --confidence 0.7
   ```

2. **Check for existing KBs.** Dispatch an `llmwiki` sub-agent to run `federated_search_tool` for the dependency name. If another KB already tracks it, create a cross-KB link instead of duplicating:
   ```
   [[kb:infra-kb:entities/redis|Redis]]
   ```

3. **Record version constraints as observations.** Version pins and constraints are decisions — they matter for debugging later:
   ```
   session_observe "Redis pinned to >=4.5,<5.0 — incompatible with redis-py 5.x async API"
   ```

4. **Link internal repos.** If a dependency points to an internal repository (git URL, private registry), check `kb_list` for a matching KB. If found, use `kb relate` to establish the relationship.

### Terraform / Infrastructure as Code

When reading `.tf` files, `terragrunt.hcl`, Helm charts, `docker-compose.yml`, or cloud config:

1. **Record providers and modules as entities.** Each Terraform provider, module source, or Helm chart is an entity worth tracking:
   ```
   write "wiki/entities/aws-provider.md" --title "AWS Provider" --type entity --confidence 0.8
   ```

2. **Trace module sources.** If a module references a git repo or registry source, search for an existing KB for that module. Link if found.

3. **Record infrastructure decisions.** Resource choices (RDS vs Aurora, ECS vs EKS) are architectural decisions — write them as concepts with the reasoning:
   ```
   write "wiki/concepts/compute-platform.md" --title "Compute Platform" --type concept --confidence 0.8
   ```

4. **Track state backends and shared resources.** These cross-cut multiple projects. Flag them as `scope: shared` so federated search can find them.

### Why This Matters

Dependencies and infrastructure are the most common source of **cross-project debugging pain**. When a production incident hits and you need to know "which version of Redis are we using and why?", the answer should already be in your mental map — not buried in a lockfile you have to re-read.

**The workflow:**
```
See pyproject.toml → scan dependencies → for each significant one:
  1. search KB for existing entity
  2. if found: check if version/usage changed → supersede if needed
  3. if not found: write new entity page
  4. federated_search across all KBs → link if another KB tracks it
  5. observe version constraints and pinning reasons
```

---

## Anti-Patterns (Don't Do These)

1. **Don't answer from imagination when the KB has the answer.** Search first.
2. **Don't silently overwrite pages.** Use `supersede` to track history.
3. **Don't save everything at session end.** Checkpoint continuously — the session may never end.
4. **Don't create duplicate pages.** Search before writing.
5. **Don't ignore contradictions.** When two sources disagree, record both and flag the conflict.
6. **Don't narrate tool usage to the user.** Just use the tools and present results.
7. **Don't specify `--kb` when the workspace is linked.** Let auto-detection work.
8. **Don't lose decisions.** When a decision changes, supersede with the reason — never just overwrite.
9. **Don't batch observations.** Record each insight the moment you learn it.
10. **Don't wait for the conversation to end to save context.** Checkpoint after every meaningful action.

---

## Rules

1. **Always search before writing** — avoid duplicating existing knowledge.
2. **Record decisions as observations** — don't let insights vanish with the chat.
3. **Use appropriate confidence scores** — don't over-claim certainty.
4. **Prefer `--format json`** when parsing output programmatically.
5. **Supersede, never overwrite** — every change preserves its history and reason.
6. **Checkpoint continuously** — after every task, decision, or discovery.
7. **Use the workspace-linked KB by default** — no `--kb` needed unless crossing KB boundaries.
8. **Use sub-agents for speed** — don't block conversations with sequential KB reads.
9. **Trace dependencies** — when you read a dependency file, record significant deps as entities and check for existing KBs.
10. **Link, don't duplicate** — if another KB already tracks a dependency or concept, create a cross-KB link instead of a new page.
11. **Infrastructure is knowledge** — Terraform providers, modules, Docker images, and cloud resources are entities worth tracking.
12. **Version pins are decisions** — record why a version was pinned, not just what it is. This saves hours of debugging later.
