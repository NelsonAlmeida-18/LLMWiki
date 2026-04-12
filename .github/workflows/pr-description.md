---
on:
  pull_request:
    types: [opened, synchronize]
  reaction: eyes
permissions:
  contents: read
  actions: read
  checks: read
safe-outputs:
  update-pull-request:
    max: 1
---

# PR Description Generator

When a pull request is opened or updated, generate a comprehensive description
based on the template below and the actual changes in the PR.

## Instructions

1. Read all changed files in this pull request. Understand the scope and intent of the changes.
2. Run the test suite and collect coverage: `cd $GITHUB_WORKSPACE && uv venv && uv pip install -e ".[dev]" && .venv/bin/python -m pytest tests/ -v --cov=llmwiki --cov-report=term-missing 2>&1`
3. Check if the "PR Checks" workflow has completed for this PR. If so, read its status (lint, type-check, test jobs).
4. Fill in the template below with concrete details from the diff and test results.
5. Update the PR description with the filled template.

## Template

Use this exact structure for the PR body:

```
## Summary

<!-- One-paragraph summary of what this PR does and why -->

## Changes

<!-- Bulleted list of specific changes, grouped by area -->

### Added
- ...

### Changed
- ...

### Removed
- ...

## Modules Affected

<!-- Which src/llmwiki/ modules are touched -->
| Module | Change Type |
|--------|-------------|
| ... | ... |

## Test Results

<!-- Fill from actual test run output -->
| Metric | Value |
|--------|-------|
| Tests passed | X / Y |
| Coverage | XX% |
| New tests added | Yes / No |

### Coverage by Module
<!-- From --cov-report=term-missing output -->
| Module | Stmts | Miss | Cover |
|--------|-------|------|-------|
| ... | ... | ... | ... |

## Checklist

- [ ] Tests pass locally (`make test`)
- [ ] Type checks pass (`make type-check`)
- [ ] Linting passes (`make lint`)
- [ ] No new `# type: ignore` added without justification
- [ ] Docstrings added for new public functions
```

## Rules

- Be factual. Only describe what the diff actually contains. Do not speculate about intent unless it is obvious from commit messages.
- If tests fail, report the failures clearly in the Test Results section.
- If coverage decreased, note which modules lost coverage.
- Keep the summary concise: 2-3 sentences max.
- Preserve any existing content the author wrote above the template (e.g., a manual note). Place the generated content below it.
