# LLMWiki KB Big Test Case (Q/A, Behavior, and Improvements)

## Test Goal

Run a broad end-to-end validation of the repository KB (`llmwiki-repo`) covering:

1. KB setup and routing
2. Q/A retrieval quality (hybrid, BM25, vector)
3. Read-path behavior
4. Alignment with repository ground truth
5. UX and quality gaps

## Test Context

- Repo: `LLMWiki`
- KB under test: `kb-repo/` (`--kb llmwiki-repo`)
- Data set size: small curated KB pages (concepts, entities, exploration)
- Commands run via: `uv run llmwiki ...`

## Test Data Snapshot

Primary KB pages used in Q/A:

- `wiki/concepts/repository-structure.md`
- `wiki/concepts/package-manager.md`
- `wiki/concepts/objectives.md`
- `wiki/entities/kb-module.md`
- `wiki/entities/wiki-module.md`
- `wiki/explorations/decisions.md`

Ground-truth references:

- `README.md`
- `pyproject.toml`
- `Makefile`
- `src/llmwiki/cli.py`
- `src/llmwiki/kb.py`
- `src/llmwiki/wiki.py`
- `src/llmwiki/search.py`
- `src/llmwiki/vectorize.py`

## End-to-End Command Set

```bash
uv run llmwiki kb info --kb llmwiki-repo
uv run llmwiki search "what package manager is used" --kb llmwiki-repo --mode hybrid --top 5
uv run llmwiki search "what package manager is used" --kb llmwiki-repo --mode bm25 --top 5
uv run llmwiki search "what package manager is used" --kb llmwiki-repo --mode vector --top 5
uv run llmwiki search "project objectives and goals" --kb llmwiki-repo --mode hybrid --top 5
uv run llmwiki search "where is kb scaffolding implemented" --kb llmwiki-repo --mode hybrid --top 5
uv run llmwiki search "how is index rebuilt" --kb llmwiki-repo --mode hybrid --top 5
uv run llmwiki search "what frontend framework is used" --kb llmwiki-repo --mode hybrid --top 5
uv run llmwiki read wiki/concepts/package-manager.md --kb llmwiki-repo
uv run llmwiki read wiki/explorations/decisions.md --kb llmwiki-repo
```

## Q/A Test Matrix

| ID   | Question                               | Expected best answer                                                                 | Top observed result                                            | Behavior assessment                                                                  |
| ---- | -------------------------------------- | ------------------------------------------------------------------------------------ | -------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| Q1-H | What package manager is used? (hybrid) | `uv` + supporting evidence (`Makefile`, `uv.lock`, `pyproject`)              | `Package Manager and Tooling` (rank #1)                      | ✅ Correct answer surfaced; hybrid scores clustered very tightly across results.     |
| Q1-B | What package manager is used? (BM25)   | Same as above                                                                        | `Package Manager and Tooling` (rank #1, strong margin)       | ✅ Best lexical precision in this small corpus.                                      |
| Q1-V | What package manager is used? (vector) | Same as above                                                                        | `Package Manager and Tooling` (rank #1)                      | ✅ Correct; semantic neighbors close behind due to compact corpus.                   |
| Q2   | What are project objectives and goals? | Persistent/compounding knowledge, multi-KB, hybrid retrieval, Obsidian compatibility | `Project Objectives` (rank #1)                               | ✅ Correct and relevant snippet.                                                     |
| Q3   | Where is KB scaffolding implemented?   | `src/llmwiki/kb.py` (`create_kb_scaffold`)                                       | `Repository Structure` (rank #1), `kb.py Module` (rank #2) | ⚠️ Correct info present, but ranking not ideal for direct implementation question. |
| Q4   | How is index rebuilt?                  | `src/llmwiki/wiki.py` (`rebuild_index`)                                          | `wiki.py Module` (rank #1)                                   | ✅ Correct and direct.                                                               |
| Q5   | What frontend framework is used?       | No applicable info / should return no relevant answer                                | Returned unrelated KB pages (objectives/package manager/etc.)  | ❌ Low precision for out-of-domain query; no “insufficient evidence” guardrail.    |

## Direct Read Behavior (Non-search)

| ID | Read target                          | Expected                                           | Observed                 | Assessment |
| -- | ------------------------------------ | -------------------------------------------------- | ------------------------ | ---------- |
| R1 | `wiki/concepts/package-manager.md` | Page text with `uv`, evidence, packaging details | Correct content returned | ✅ Works   |
| R2 | `wiki/explorations/decisions.md`   | Decisions list from KB page                        | Correct content returned | ✅ Works   |

## Ground-Truth Cross-Reference Summary

| Claim area              | KB claim status vs code/docs | Notes                                                                     |
| ----------------------- | ---------------------------- | ------------------------------------------------------------------------- |
| Repository structure    | ✅ Accurate                  | Matches root layout and module boundaries.                                |
| Package manager/tooling | ✅ Accurate                  | `uv` flow in `Makefile`; script/build metadata in `pyproject.toml`. |
| Objectives              | ✅ Accurate                  | Matches `README.md` problem/solution/properties.                        |
| Core decisions          | ✅ Mostly accurate           | Confirmed by `cli.py`, `search.py`, `vectorize.py`, `config.py`.  |
| KB module ownership     | ✅ Accurate                  | `kb.py` scaffold + validation functions present.                        |
| Wiki module ownership   | ✅ Accurate                  | Wikilinks, CRUD, log, index rebuild present in `wiki.py`.               |

## Observed Runtime/UX Behavior

1. **Model load chatter on vector/hybrid searches**

   - Repeated warnings and load reports are printed to terminal.
   - Includes HF unauthenticated warning and sentence-transformer load report each run.
   - Impact: noisy UX, harder to scan result tables.
2. **Tight score clustering in hybrid mode**

   - Hybrid results often cluster around almost-identical low values (`~0.03` in this run).
   - Impact: ranking looks weakly discriminative for small corpora.
3. **Out-of-domain question handling**

   - No “no reliable answer” behavior for clearly unsupported question (`frontend framework`).
   - Impact: plausible but irrelevant results can appear answer-like.
4. **Formatting/rendering limitations in terminal path**

   - Prior run showed wikilinks rendered as `[]` in some terminal output despite correct file content.
   - Impact: reduced readability and trust in fetched output display.

## What Could Be Better (Actionable Improvements)

1. **Add relevance threshold + abstention behavior**

   - If top fused score (or score delta) is below threshold, return `No reliable results found`.
   - Prevents false confidence for unsupported queries.
2. **Expose richer score diagnostics**

   - Add optional output fields for per-stream contribution (`bm25_score`, `vector_score`, `fused_score`).
   - Helps debug ranking quality and tune retrieval.
3. **Improve entity/implementation-query ranking**

   - Bias results when query contains “where is implemented”, “function”, “module”, “file”, etc.
   - Boost entity/module pages relative to broad concept pages.
4. **Reduce model-load noise**

   - Cache embedding model lifecycle more aggressively and suppress non-critical logs.
   - Add `--quiet` mode to keep CLI output clean for agent workflows.
5. **Harden rendering for wikilinks**

   - Ensure table/snippet rendering preserves `[[...]]` text and does not collapse to `[]`.
   - Add tests for terminal rendering edge cases.
6. **Add explicit confidence policy for Q/A composition**

   - Include a “confidence + evidence count” summary in search output.
   - Encourage safer answer synthesis in downstream agent flows.

## Suggested Acceptance Criteria for Next Iteration

1. Unsupported query returns abstention/no-result when relevance threshold fails.
2. Implementation-location queries rank module/entity pages at #1 for known facts.
3. Hybrid output can optionally show per-stream scoring breakdown.
4. Vector/hybrid runs avoid repeated noisy model-load output in normal mode.
5. Wikilinks render consistently in terminal output and snippets.

## Overall Result

- **Knowledge correctness:** High (validated against repository ground truth).
- **Retrieval usefulness:** Good for known in-domain questions.
- **Main risk:** False-positive relevance on unsupported/out-of-domain questions and noisy runtime UX.
