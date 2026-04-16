---
confidence: 0.95
created: '2026-04-15'
tags:
- python
- tooling
- packaging
title: Package Manager and Tooling
type: concept
updated: '2026-04-15'
---

The project uses uv as the primary package/environment manager.

Evidence: Makefile uses uv venv and uv pip install commands, and uv.lock is tracked.

Packaging details: build backend is hatchling, dependencies are in pyproject.toml, and CLI entrypoint is llmwiki = "llmwiki.cli:app".
