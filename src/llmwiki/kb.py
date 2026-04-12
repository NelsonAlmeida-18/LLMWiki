"""Knowledge base management — directory scaffolding and validation."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003 — used at runtime
from textwrap import dedent

_DEFAULT_SCHEMA = dedent("""\
    ---
    title: Schema
    ---
    # Schema

    This file defines the conventions for this knowledge base.

    ## Page Types

    - **entity** — A person, project, library, tool, or organization.
    - **concept** — An idea, pattern, principle, or technique.
    - **source** — A summary of an ingested source document.
    - **exploration** — A crystallized analysis or query result.

    ## Conventions

    - Every wiki page has YAML frontmatter with: title, type, tags,
      created, updated, confidence, sources.
    - Use `[[wikilinks]]` for cross-references.
    - Confidence ranges from 0.0 (speculative) to 1.0 (verified).
""")

_DEFAULT_INDEX = dedent("""\
    ---
    title: Index
    ---
    # Index

    Content catalog for this knowledge base. Auto-maintained by LLMWiki.
""")

_DEFAULT_LOG = dedent("""\
    ---
    title: Log
    ---
    # Operation Log

    Chronological append-only log of operations.
""")


def _default_kb_yaml(name: str, description: str, tags: list[str]) -> str:
    import yaml

    data = {"name": name, "description": description, "tags": tags}
    return yaml.dump(data, default_flow_style=False, sort_keys=False)


# Directories to create inside a new KB
_DIRS = [
    "raw/articles",
    "raw/papers",
    "raw/transcripts",
    "raw/assets",
    "wiki/entities",
    "wiki/concepts",
    "wiki/sources",
    "wiki/explorations",
    "sessions/archive",
    ".vector",
    ".obsidian",
]


def create_kb_scaffold(
    kb_path: Path,
    name: str,
    description: str = "",
    tags: list[str] | None = None,
) -> Path:
    """Create the full directory scaffold for a new knowledge base.

    Returns the resolved kb_path.
    Raises FileExistsError if kb_path already exists and is non-empty.
    """
    kb_path = kb_path.resolve()
    if kb_path.exists() and any(kb_path.iterdir()):
        msg = f"Directory already exists and is not empty: {kb_path}"
        raise FileExistsError(msg)

    # Create directories
    for d in _DIRS:
        (kb_path / d).mkdir(parents=True, exist_ok=True)

    # Seed files
    (kb_path / ".schema.md").write_text(_DEFAULT_SCHEMA)
    (kb_path / "wiki" / "index.md").write_text(_DEFAULT_INDEX)
    (kb_path / "log.md").write_text(_DEFAULT_LOG)
    (kb_path / ".llmwiki.yaml").write_text(_default_kb_yaml(name, description, tags or []))

    return kb_path


def validate_kb(kb_path: Path) -> list[str]:
    """Check that a KB directory has the expected structure.

    Returns a list of issues (empty = valid).
    """
    issues: list[str] = []
    kb_path = kb_path.resolve()

    if not kb_path.is_dir():
        issues.append(f"Not a directory: {kb_path}")
        return issues

    required_files = [".schema.md", ".llmwiki.yaml", "log.md", "wiki/index.md"]
    for f in required_files:
        if not (kb_path / f).exists():
            issues.append(f"Missing: {f}")

    required_dirs = ["raw", "wiki", "sessions", ".vector"]
    for d in required_dirs:
        if not (kb_path / d).is_dir():
            issues.append(f"Missing directory: {d}")

    return issues
