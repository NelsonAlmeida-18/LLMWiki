"""MCP server — expose LLMWiki operations as Model Context Protocol tools."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from llmwiki.config import Registry

mcp = FastMCP("llmwiki", instructions="LLMWiki knowledge management system")

# ── Helpers ─────────────────────────────────────────────────


def _get_registry() -> Registry:
    import os

    env_path = os.environ.get("LLMWIKI_REGISTRY_PATH")
    if env_path:
        return Registry(registry_path=Path(env_path))
    return Registry()


def _resolve_kb(kb_name: str | None) -> Path:
    registry = _get_registry()
    entry = registry.resolve(kb_name=kb_name, workspace=str(Path.cwd()))
    if entry is None:
        msg = f"No knowledge base found for name={kb_name!r}. Use kb_list to see available KBs."
        raise ValueError(msg)
    return Path(entry.path)


def _json(data: object) -> str:
    def _default(obj: object) -> object:
        if isinstance(obj, Path):
            return str(obj)
        msg = f"Object of type {type(obj).__name__} is not JSON serializable"
        raise TypeError(msg)

    return json.dumps(data, indent=2, default=_default)


# ── KB tools ────────────────────────────────────────────────


@mcp.tool()
def kb_list() -> str:
    """List all registered knowledge bases."""
    registry = _get_registry()
    entries = registry.list_entries()
    return _json([e.to_dict() for e in entries])


@mcp.tool()
def kb_info(kb: str | None = None) -> str:
    """Show details and validation status of a knowledge base.

    Args:
        kb: Knowledge base name. Omit to auto-detect from workspace.
    """
    from llmwiki.kb import validate_kb

    registry = _get_registry()
    entry = registry.resolve(kb_name=kb, workspace=str(Path.cwd()))
    if entry is None:
        return _json({"error": "No knowledge base found"})

    issues = validate_kb(Path(entry.path))
    data = entry.to_dict()
    data["issues"] = issues
    data["valid"] = len(issues) == 0
    return _json(data)


# ── Search ──────────────────────────────────────────────────


@mcp.tool()
def search(query: str, kb: str | None = None, top: int = 10, mode: str = "hybrid") -> str:
    """Search the knowledge base.

    Args:
        query: The search query.
        kb: Knowledge base name. Omit to auto-detect from workspace.
        top: Maximum number of results.
        mode: Search mode — "hybrid", "bm25", or "vector".
    """
    from llmwiki.search import bm25_search, hybrid_search, vector_search

    kb_path = _resolve_kb(kb)

    if mode == "bm25":
        results = bm25_search(query, kb_path, top_n=top)
    elif mode == "vector":
        results = vector_search(query, kb_path, top_n=top)
    else:
        results = hybrid_search(query, kb_path, top_n=top)

    return _json([asdict(r) for r in results])


# ── Read / Write ────────────────────────────────────────────


@mcp.tool()
def read(page: str, kb: str | None = None) -> str:
    """Read a wiki page and return its content and metadata.

    Args:
        page: Page path relative to KB root (e.g. "wiki/concepts/caching.md").
        kb: Knowledge base name. Omit to auto-detect from workspace.
    """
    from llmwiki.wiki import read_page

    kb_path = _resolve_kb(kb)
    page_path = kb_path / page

    try:
        post = read_page(page_path)
    except FileNotFoundError:
        return _json({"error": f"Page not found: {page}"})

    return _json({"metadata": dict(post.metadata), "content": post.content})


@mcp.tool()
def write(
    page: str,
    content: str = "",
    title: str | None = None,
    page_type: str = "concept",
    tags: str = "",
    confidence: float = 0.5,
    kb: str | None = None,
) -> str:
    """Write or update a wiki page.

    Args:
        page: Page path relative to KB root (e.g. "wiki/concepts/caching.md").
        content: Page body content.
        title: Page title.
        page_type: Page type — concept, entity, source, exploration, comparison.
        tags: Comma-separated tags.
        confidence: Confidence score 0.0-1.0.
        kb: Knowledge base name. Omit to auto-detect from workspace.
    """
    from llmwiki.wiki import append_log, rebuild_index, write_page

    kb_path = _resolve_kb(kb)
    page_path = kb_path / page

    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []
    metadata: dict[str, object] = {"type": page_type, "tags": tag_list, "confidence": confidence}
    if title:
        metadata["title"] = title

    write_page(page_path, content, metadata)
    append_log(kb_path, f"write {page}")
    rebuild_index(kb_path)

    try:
        from llmwiki.vectorize import embed_page

        embed_page(page_path, kb_path)
    except Exception:  # noqa: S110
        pass

    return _json({"status": "ok", "page": page})


# ── Ingest ──────────────────────────────────────────────────


@mcp.tool()
def ingest(source_path: str, kb: str | None = None) -> str:
    """Ingest a source document into the knowledge base.

    Args:
        source_path: Absolute path to the source file.
        kb: Knowledge base name. Omit to auto-detect from workspace.
    """
    from llmwiki.ingest import ingest_source

    kb_path = _resolve_kb(kb)
    src = Path(source_path)

    if not src.exists():
        return _json({"error": f"Source file not found: {source_path}"})

    result = ingest_source(src, kb_path)
    return _json(
        {
            "source_page": str(result.source_page.relative_to(kb_path)),
            "created_pages": [str(p.relative_to(kb_path)) for p in result.created_pages],
            "skipped": result.skipped,
            "contradictions": [
                {
                    "page": str(c.page_path.name),
                    "field": c.field,
                    "existing": c.existing_value,
                    "new": c.new_value,
                }
                for c in result.contradictions
            ],
        }
    )


# ── Session tools ───────────────────────────────────────────


@mcp.tool()
def session_start(kb: str | None = None) -> str:
    """Start a new session or resume the existing active session.

    Args:
        kb: Knowledge base name. Omit to auto-detect from workspace.
    """
    from llmwiki.session import start_session
    from llmwiki.wiki import append_log

    kb_path = _resolve_kb(kb)
    info = start_session(kb_path)
    append_log(kb_path, f"session start: {info.title}")
    return _json(asdict(info))


@mcp.tool()
def session_end(summary: str = "", kb: str | None = None) -> str:
    """End the active session, archive it, and consolidate observations.

    Args:
        summary: Summary of what was accomplished in this session.
        kb: Knowledge base name. Omit to auto-detect from workspace.
    """
    from llmwiki.session import consolidate_session, end_session
    from llmwiki.wiki import append_log

    kb_path = _resolve_kb(kb)

    try:
        info = end_session(kb_path, summary=summary)
    except FileNotFoundError:
        return _json({"error": "No active session to end"})

    append_log(kb_path, f"session end: {info.title}")

    page = consolidate_session(kb_path, info)
    if page:
        append_log(kb_path, f"session consolidate: {page.relative_to(kb_path)}")

    data = asdict(info)
    data["consolidated"] = str(page.relative_to(kb_path)) if page else None
    return _json(data)


@mcp.tool()
def session_latest(kb: str | None = None) -> str:
    """Show the current active session.

    Args:
        kb: Knowledge base name. Omit to auto-detect from workspace.
    """
    from llmwiki.session import get_latest

    kb_path = _resolve_kb(kb)
    info = get_latest(kb_path)
    return _json(asdict(info) if info else None)


@mcp.tool()
def session_observe(observation: str, kb: str | None = None) -> str:
    """Record an observation to the active session.

    Args:
        observation: The observation text to record.
        kb: Knowledge base name. Omit to auto-detect from workspace.
    """
    from llmwiki.session import add_observation

    kb_path = _resolve_kb(kb)

    try:
        info = add_observation(kb_path, observation)
    except FileNotFoundError:
        return _json({"error": "No active session. Start one first."})

    return _json({"observation_count": len(info.observations)})


# ── Entry point ─────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()
