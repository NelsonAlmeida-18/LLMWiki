# LLMWiki — Copilot Instructions

You have access to **LLMWiki**, a persistent knowledge management system.
Use it to accumulate knowledge across sessions instead of rediscovering it each time.

## Quick Reference

```bash
# Session lifecycle (always start a session first)
llmwiki session start --kb <name>
llmwiki session observe "<insight>" --kb <name>
llmwiki session end --summary "<summary>" --kb <name>

# Search before answering (prefer --format=json for structured parsing)
llmwiki search "<query>" --kb <name> --format json
llmwiki search "<query>" --kb <name> --mode bm25 --format json

# Read a specific page
llmwiki read <page-path> --kb <name> --format json

# Write/update knowledge
llmwiki write <page-path> --kb <name> --content "<body>" --title "<title>" --type concept --confidence 0.8

# Ingest a source document
llmwiki ingest <file-path> --kb <name>

# KB management
llmwiki kb list --format json
llmwiki kb info --kb <name> --format json
```

## Workflow

### 1. Start Every Conversation with a Session

```bash
llmwiki session start --kb <name>
```

This creates or resumes `sessions/latest.md`. All observations are persisted here.

### 2. Search Before Answering

Before answering questions about a topic the KB covers, search first:

```bash
llmwiki search "relevant query" --kb <name> --format json
```

Use the results to ground your answer. Cite page paths when referencing KB content.

### 3. Record Observations

When you learn something new during the conversation — a decision, a finding, a correction — record it:

```bash
llmwiki session observe "We decided to use PostgreSQL instead of MySQL for the user store" --kb <name>
```

### 4. Crystallize Insights into Pages

When an observation is significant enough to become permanent knowledge, write it as a wiki page:

```bash
llmwiki write wiki/concepts/database-choice.md \
  --kb <name> \
  --title "Database Choice" \
  --type concept \
  --tags "architecture,database" \
  --confidence 0.9 \
  --content "We chose PostgreSQL for the user store because..."
```

Page types: `concept`, `entity`, `source`, `exploration`, `comparison`.

### 5. End the Session

```bash
llmwiki session end --summary "Discussed database migration strategy, decided on PostgreSQL" --kb <name>
```

This archives the session and consolidates observations into a wiki page.

## JSON Output

All commands that produce output support `--format json` for structured parsing.
Use this when you need to programmatically process results rather than display them.

## Page Confidence Scale

| Score | Meaning |
|-------|---------|
| 0.9–1.0 | Verified fact, multiple sources agree |
| 0.7–0.8 | Strong evidence from a single source |
| 0.5–0.6 | Reasonable inference, limited evidence |
| 0.3–0.4 | Speculation or early hypothesis |
| 0.1–0.2 | Uncertain, needs investigation |

## KB Discovery

To find which KB to use:

```bash
llmwiki kb list --format json
```

If the workspace is linked to a KB, you can omit `--kb` and it will auto-resolve.

## Rules

1. **Always search before writing** — avoid duplicating existing knowledge.
2. **Record decisions as observations** — don't let insights vanish with the chat.
3. **Use appropriate confidence scores** — don't over-claim certainty.
4. **Prefer `--format json`** when parsing output programmatically.
5. **End sessions cleanly** — this triggers consolidation of observations into wiki pages.
