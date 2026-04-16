---
confidence: 0.88
created: '2026-04-15'
tags:
- architecture
- decisions
title: Notable Technical Decisions
type: exploration
updated: '2026-04-15'
---

This page captures explicit and implicit decisions visible in docs and code.

Key decisions: Python CLI stack (Typer + Rich), file-based KB layout with markdown + YAML frontmatter, central KB registry for routing, hybrid retrieval (BM25 + vector), local embeddings with sentence-transformers + ChromaDB, and strict quality tooling (ruff, mypy, pytest).

Workspace decision: KB llmwiki-repo was created at kb-repo and linked to this repository.
