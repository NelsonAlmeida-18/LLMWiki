# KB Ground-Truth Cross-Reference Findings

## Scope
Compared knowledge captured in `kb-repo/wiki/*` against repository source-of-truth files:

- `README.md`
- `pyproject.toml`
- `Makefile`
- `src/llmwiki/cli.py`
- `src/llmwiki/kb.py`
- `src/llmwiki/wiki.py`
- CLI retrieval output from `uv run llmwiki search ...` and `uv run llmwiki read ...`

## Findings

| KB page | Claim summary | Ground truth | Result | Evidence |
| --- | --- | --- | --- | --- |
| `wiki/concepts/repository-structure.md` | Repo is a Python CLI project with `src/llmwiki`, tests, docs, KB folders, and key root files. | Matches current repository layout and CLI module placement. | ✅ Correct | `src/llmwiki/cli.py:1-26`, root tree (includes `docs/`, `tests/`, `kb-test/`, `kb-repo/`, `pyproject.toml`, `uv.lock`, `Makefile`) |
| `wiki/concepts/package-manager.md` | `uv` is primary package/environment manager; packaging via Hatchling; CLI script entrypoint in `pyproject.toml`. | All items confirmed in build and make config. | ✅ Correct | `Makefile:4,16,19,22`, `pyproject.toml:19-20,33-35` |
| `wiki/concepts/objectives.md` | Persistent, compounding knowledge system with multi-KB routing, hybrid retrieval, Obsidian compatibility, Copilot CLI workflow. | Directly aligned with documented goals/properties. | ✅ Correct | `README.md:3,20,24-30` |
| `wiki/explorations/decisions.md` | Typer+Rich CLI, markdown+frontmatter KB, central registry, BM25+vector search, Chroma+sentence-transformers, strict quality tooling. | Implementation and dependency config confirm these decisions. | ✅ Correct | `src/llmwiki/cli.py:8-11`, `pyproject.toml:9-16,24-31`, `src/llmwiki/search.py:1-7,155-167`, `src/llmwiki/vectorize.py:1-8,165-183`, `src/llmwiki/config.py:14-16,50-56` |
| `wiki/entities/kb-module.md` | `kb.py` handles KB scaffold + validation. | Confirmed by `create_kb_scaffold` and `validate_kb`. | ✅ Correct | `src/llmwiki/kb.py:73-99,102-124` |
| `wiki/entities/wiki-module.md` | `wiki.py` handles wikilinks, page CRUD, log append, index rebuild. | Confirmed by module functions. | ✅ Correct | `src/llmwiki/wiki.py:14-29,72-113,118-128,133-175` |

## Retrieval Behavior Notes (from KB fetch attempts)

1. `llmwiki search "package manager" --mode hybrid` returned valid KB pages, but ranking was not semantically ideal for this small dataset (top result was not the package-manager page).
2. `llmwiki read ...`/search snippet rendering displayed wikilinks like `[[...]]` as `[]` in terminal output, while the markdown files themselves contain proper wikilinks.

Example:
- File content: `kb-repo/wiki/concepts/repository-structure.md` contains `[[entities/kb-module|kb.py]]`.
- CLI-rendered output displayed `KB scaffolding: []. Wiki I/O: [].`

## Conclusion

KB content is largely accurate versus repository ground truth (all reviewed claims validated).
One practical gap was observed in terminal rendering/retrieval presentation (wikilinks rendered as `[]`), which can reduce readability during CLI-based fetching even when stored markdown is correct.
