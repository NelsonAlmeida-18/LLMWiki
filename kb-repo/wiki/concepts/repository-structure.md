---
confidence: 0.93
created: '2026-04-15'
tags:
- architecture
- layout
title: Repository Structure
type: concept
updated: '2026-04-15'
---

The repository is organized as a Python CLI package with docs, tests, and KB folders.

Key top-level areas: src/llmwiki, tests, docs, kb-test, kb-repo, pyproject.toml + uv.lock, and Makefile.

CLI entrypoint: src/llmwiki/cli.py. KB scaffolding: [[entities/kb-module|kb.py]]. Wiki I/O: [[entities/wiki-module|wiki.py]].
