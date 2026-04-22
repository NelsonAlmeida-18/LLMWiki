"""Wiki page CRUD with Obsidian compatibility."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import frontmatter

# ── Wikilink parsing ────────────────────────────────────────

# Pattern: double-bracket wikilinks with optional pipe alias
_WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")

# Pattern: cross-KB wikilinks  [[kb:other-name:page|alias]]
_CROSS_KB_WIKILINK_RE = re.compile(r"\[\[kb:([^:|\]]+):([^\]|]+)(?:\|([^\]]+))?\]\]")


def parse_wikilinks(text: str) -> list[tuple[str, str | None]]:
    """Extract wikilinks from markdown text.

    Returns list of (target, alias) tuples. alias is None for [[target]].
    Cross-KB links (``[[kb:name:page]]``) are excluded — use
    :func:`parse_cross_kb_wikilinks` for those.
    """
    # Exclude cross-KB links from regular wikilink results
    cross_kb_spans = {m.span() for m in _CROSS_KB_WIKILINK_RE.finditer(text)}
    results: list[tuple[str, str | None]] = []
    for m in _WIKILINK_RE.finditer(text):
        if m.span() not in cross_kb_spans and not m.group(1).strip().startswith("kb:"):
            results.append((m.group(1).strip(), m.group(2).strip() if m.group(2) else None))
    return results


def parse_cross_kb_wikilinks(text: str) -> list[tuple[str, str, str | None]]:
    """Extract cross-KB wikilinks from markdown text.

    Returns list of (kb_name, target, alias) tuples.
    Syntax: ``[[kb:other-name:page|alias]]``
    """
    return [(m.group(1).strip(), m.group(2).strip(), m.group(3).strip() if m.group(3) else None) for m in _CROSS_KB_WIKILINK_RE.finditer(text)]


def resolve_wikilink(target: str, wiki_root: Path) -> Path | None:
    """Resolve a wikilink target to a file path under wiki_root.

    Tries: target.md, target/index.md, and exact path.
    Returns None if not found.
    """
    candidates = [
        wiki_root / f"{target}.md",
        wiki_root / target / "index.md",
        wiki_root / target,
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def resolve_cross_kb_wikilink(
    kb_name: str,
    target: str,
    registry: object,
) -> Path | None:
    """Resolve a cross-KB wikilink to an absolute file path.

    *registry* must be a :class:`llmwiki.config.Registry` instance (typed as
    ``object`` to avoid a circular import).
    """
    entry = registry.get(kb_name)  # type: ignore[union-attr]
    if entry is None:
        return None
    wiki_root = Path(entry.path) / "wiki"
    return resolve_wikilink(target, wiki_root)


# ── Frontmatter helpers ─────────────────────────────────────


def default_frontmatter(
    title: str,
    page_type: str = "concept",
    tags: list[str] | None = None,
    confidence: float = 0.5,
    sources: list[str] | None = None,
    scope: str = "shared",
) -> dict[str, object]:
    """Build a default frontmatter dict for a new wiki page."""
    today = date.today().isoformat()
    return {
        "title": title,
        "type": page_type,
        "tags": tags or [],
        "created": today,
        "updated": today,
        "confidence": confidence,
        "sources": sources or [],
        "supersedes": [],
        "relationships": [],
        "scope": scope,
    }


# ── Page CRUD ───────────────────────────────────────────────


def read_page(page_path: Path) -> frontmatter.Post:
    """Read a wiki page, returning a frontmatter.Post (metadata + content)."""
    if not page_path.exists():
        msg = f"Page not found: {page_path}"
        raise FileNotFoundError(msg)
    return frontmatter.load(str(page_path))


def write_page(
    page_path: Path,
    content: str,
    metadata: dict[str, object] | None = None,
) -> Path:
    """Write a wiki page with YAML frontmatter.

    If the page exists, updates 'updated' in frontmatter.
    If new, uses the provided metadata or defaults.
    """
    page_path.parent.mkdir(parents=True, exist_ok=True)

    if page_path.exists():
        existing = frontmatter.load(str(page_path))
        if metadata:
            existing.metadata.update(metadata)
        existing.metadata["updated"] = date.today().isoformat()
        existing.content = content
        page_path.write_text(frontmatter.dumps(existing))
    else:
        meta = metadata or default_frontmatter(page_path.stem.replace("-", " ").title())
        post = frontmatter.Post(content, **meta)
        page_path.write_text(frontmatter.dumps(post))

    return page_path


def update_frontmatter(page_path: Path, updates: dict[str, object]) -> None:
    """Update specific frontmatter fields on an existing page."""
    post = read_page(page_path)
    post.metadata.update(updates)
    post.metadata["updated"] = date.today().isoformat()
    page_path.write_text(frontmatter.dumps(post))


def supersede_page(
    page_path: Path,
    new_content: str,
    new_metadata: dict[str, object] | None = None,
    reason: str = "",
) -> Path:
    """Update a page while preserving its previous version in frontmatter.

    Stores a snapshot of the old ``confidence``, ``updated``, and content
    hash in ``supersedes`` so the knowledge evolution is traceable.
    Returns *page_path*.
    """
    import hashlib

    post = read_page(page_path)

    # Build a lightweight snapshot of the old state
    old_snapshot: dict[str, object] = {
        "confidence": post.metadata.get("confidence", 0.5),
        "updated": post.metadata.get("updated", ""),
        "content_hash": hashlib.sha256(post.content.encode()).hexdigest()[:12],
        "superseded_at": date.today().isoformat(),
    }
    if reason:
        old_snapshot["reason"] = reason

    supersedes: list[object] = list(post.metadata.get("supersedes", []))
    supersedes.append(old_snapshot)

    # Apply updates
    if new_metadata:
        post.metadata.update(new_metadata)
    post.metadata["supersedes"] = supersedes
    post.metadata["updated"] = date.today().isoformat()
    post.content = new_content
    page_path.write_text(frontmatter.dumps(post))

    return page_path


# ── Log ─────────────────────────────────────────────────────


def append_log(kb_path: Path, message: str) -> None:
    """Append a timestamped entry to the KB's log.md."""
    from datetime import UTC, datetime

    log_path = kb_path / "log.md"
    timestamp = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    entry = f"- [{timestamp}] {message}\n"

    with log_path.open("a") as f:
        f.write(entry)


# ── Index ───────────────────────────────────────────────────


def rebuild_index(kb_path: Path) -> Path:
    """Rebuild wiki/index.md from all .md files under wiki/."""
    wiki_dir = kb_path / "wiki"
    index_path = wiki_dir / "index.md"

    pages: list[dict[str, str]] = []
    for md_file in sorted(wiki_dir.rglob("*.md")):
        if md_file.name == "index.md":
            continue
        try:
            post = frontmatter.load(str(md_file))
            title = str(post.metadata.get("title", md_file.stem))
            page_type = str(post.metadata.get("type", "unknown"))
        except Exception:  # fallback for malformed frontmatter
            title = md_file.stem
            page_type = "unknown"

        rel = md_file.relative_to(wiki_dir)
        pages.append({"title": title, "type": page_type, "path": str(rel)})

    # Build index content
    lines = [
        "---",
        "title: Index",
        "---",
        "# Index",
        "",
        "Content catalog for this knowledge base. Auto-maintained by LLMWiki.",
        "",
    ]

    if pages:
        lines.append("| Title | Type | Path |")
        lines.append("| --- | --- | --- |")
        for p in pages:
            wikilink = f"[[{p['path'].removesuffix('.md')}|{p['title']}]]"
            lines.append(f"| {wikilink} | {p['type']} | `{p['path']}` |")
    else:
        lines.append("*No pages yet.*")

    lines.append("")
    index_path.write_text("\n".join(lines))
    return index_path
