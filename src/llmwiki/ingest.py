"""Source ingestion pipeline.

Reads source documents (markdown with optional frontmatter), extracts
entities/concepts, creates wiki pages, and detects contradictions.
"""

from __future__ import annotations

import contextlib
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path  # noqa: TC003 — used at runtime

import frontmatter

from llmwiki.graph import add_relationship
from llmwiki.wiki import (
    append_log,
    default_frontmatter,
    parse_wikilinks,
    read_page,
    rebuild_index,
    write_page,
)

# ── Data classes ────────────────────────────────────────────


@dataclass
class Section:
    """A heading-delimited block of a markdown document."""

    heading: str
    level: int
    content: str


@dataclass
class SourceDoc:
    """Parsed representation of a source document."""

    path: Path
    title: str
    content: str
    metadata: dict[str, object]
    sections: list[Section]


@dataclass
class ExtractedItem:
    """An entity or concept extracted from a source."""

    name: str
    page_type: str
    context: str
    confidence: float = 0.5


@dataclass
class Contradiction:
    """A detected conflict between new and existing wiki content."""

    page_path: Path
    field: str  # "confidence", "type", or "content"
    existing_value: str
    new_value: str
    similarity_score: float | None = None  # cosine similarity for content contradictions


@dataclass
class IngestResult:
    """Result of an ingest operation."""

    source_page: Path
    created_pages: list[Path] = field(default_factory=list)
    updated_pages: list[Path] = field(default_factory=list)
    contradictions: list[Contradiction] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


# ── Source parsing ──────────────────────────────────────────

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)


def parse_source(source_path: Path) -> SourceDoc:
    """Parse a markdown source file into a structured SourceDoc.

    Handles files with and without YAML frontmatter.
    """
    if not source_path.exists():
        msg = f"Source file not found: {source_path}"
        raise FileNotFoundError(msg)

    post = frontmatter.load(str(source_path))
    metadata = dict(post.metadata)
    title = str(metadata.get("title", source_path.stem.replace("-", " ").title()))
    sections = _split_sections(post.content)

    return SourceDoc(
        path=source_path,
        title=title,
        content=post.content,
        metadata=metadata,
        sections=sections,
    )


def _split_sections(text: str) -> list[Section]:
    """Split markdown text into sections delimited by headings."""
    headings = list(_HEADING_RE.finditer(text))
    if not headings:
        return [Section(heading="", level=0, content=text.strip())]

    sections: list[Section] = []

    pre = text[: headings[0].start()].strip()
    if pre:
        sections.append(Section(heading="", level=0, content=pre))

    for i, match in enumerate(headings):
        level = len(match.group(1))
        heading = match.group(2).strip()
        start = match.end()
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        content = text[start:end].strip()
        sections.append(Section(heading=heading, level=level, content=content))

    return sections


# ── Extraction ──────────────────────────────────────────────


def extract_items(doc: SourceDoc) -> list[ExtractedItem]:
    """Extract entities and concepts from a parsed source document.

    Uses two strategies:
    1. Explicit frontmatter lists (``entities`` and ``concepts`` keys)
    2. Wikilinks already present in the source text
    """
    items: list[ExtractedItem] = []
    seen: set[str] = set()

    for name in _as_str_list(doc.metadata.get("entities", [])):
        key = f"entity:{_slugify(name)}"
        if key not in seen:
            seen.add(key)
            items.append(
                ExtractedItem(
                    name=name,
                    page_type="entity",
                    context=f"Declared in source frontmatter of '{doc.title}'",
                    confidence=0.7,
                )
            )

    for name in _as_str_list(doc.metadata.get("concepts", [])):
        key = f"concept:{_slugify(name)}"
        if key not in seen:
            seen.add(key)
            items.append(
                ExtractedItem(
                    name=name,
                    page_type="concept",
                    context=f"Declared in source frontmatter of '{doc.title}'",
                    confidence=0.7,
                )
            )

    for target, _alias in parse_wikilinks(doc.content):
        if target.startswith(("entities/", "entity/")):
            page_type = "entity"
            name = target.split("/", 1)[1]
        elif target.startswith(("concepts/", "concept/")):
            page_type = "concept"
            name = target.split("/", 1)[1]
        else:
            page_type = "concept"
            name = target

        key = f"{page_type}:{_slugify(name)}"
        if key not in seen:
            seen.add(key)
            items.append(
                ExtractedItem(
                    name=name,
                    page_type=page_type,
                    context=_find_context(doc.content, target),
                    confidence=0.5,
                )
            )

    return items


def _as_str_list(val: object) -> list[str]:
    """Coerce a value to a list of non-empty strings."""
    if isinstance(val, list):
        return [str(v) for v in val if v]
    if isinstance(val, str):
        return [v.strip() for v in val.split(",") if v.strip()]
    return []


def _find_context(text: str, target: str, radius: int = 100) -> str:
    """Return a text snippet surrounding the first wikilink to *target*."""
    pattern = re.compile(re.escape(f"[[{target}") + r"[|\]]")
    match = pattern.search(text)
    if not match:
        return ""
    start = max(0, match.start() - radius)
    end = min(len(text), match.end() + radius)
    snippet = text[start:end].strip()
    if start > 0:
        snippet = "..." + snippet
    if end < len(text):
        snippet = snippet + "..."
    return snippet


def _slugify(name: str) -> str:
    """Convert a name to a filesystem-safe slug."""
    slug = name.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_]+", "-", slug)
    return slug.strip("-")


# ── Contradiction detection ─────────────────────────────────

# Threshold below which content is considered contradictory (cosine similarity)
_CONTENT_CONTRADICTION_THRESHOLD = 0.3


def _content_similarity(text_a: str, text_b: str) -> float | None:
    """Compute cosine similarity between two texts using sentence-transformers.

    Returns None if the embedding model is unavailable.
    """
    if not text_a.strip() or not text_b.strip():
        return None
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer("all-MiniLM-L6-v2")
        embeddings = model.encode([text_a, text_b])
        # Cosine similarity from dot product of normalized vectors
        import numpy as np  # type: ignore[import-not-found]

        a, b = embeddings[0], embeddings[1]
        dot = float(np.dot(a, b))
        norm = float(np.linalg.norm(a) * np.linalg.norm(b))
        return dot / norm if norm > 0 else 0.0
    except Exception:
        return None


def detect_contradictions(
    kb_path: Path,
    items: list[ExtractedItem],
    *,
    source_content: str = "",
) -> list[Contradiction]:
    """Check extracted items against existing wiki pages for conflicts.

    Detects:
    - Confidence divergence (> 0.3)
    - Type mismatches
    - Content contradictions (low semantic similarity when source_content provided)
    """
    contradictions: list[Contradiction] = []
    wiki_dir = kb_path / "wiki"

    for item in items:
        subdir = "entities" if item.page_type == "entity" else "concepts"
        page_path = wiki_dir / subdir / f"{_slugify(item.name)}.md"

        if not page_path.exists():
            continue

        try:
            existing = read_page(page_path)
        except FileNotFoundError:
            continue

        existing_confidence = float(existing.metadata.get("confidence", 0.5))
        if abs(existing_confidence - item.confidence) > 0.3:
            contradictions.append(
                Contradiction(
                    page_path=page_path,
                    field="confidence",
                    existing_value=str(existing_confidence),
                    new_value=str(item.confidence),
                )
            )

        existing_type = str(existing.metadata.get("type", ""))
        if existing_type and existing_type != item.page_type:
            contradictions.append(
                Contradiction(
                    page_path=page_path,
                    field="type",
                    existing_value=existing_type,
                    new_value=item.page_type,
                )
            )

        # Semantic content comparison
        if source_content:
            existing_text = existing.content.strip()
            # Use item context as the comparison text; fall back to full source
            new_text = item.context if item.context else source_content
            sim = _content_similarity(existing_text, new_text)
            if sim is not None and sim < _CONTENT_CONTRADICTION_THRESHOLD:
                contradictions.append(
                    Contradiction(
                        page_path=page_path,
                        field="content",
                        existing_value=existing_text[:200],
                        new_value=new_text[:200],
                        similarity_score=sim,
                    )
                )

    return contradictions


# ── Page creation helpers ───────────────────────────────────


def _create_source_page(
    kb_path: Path,
    doc: SourceDoc,
    items: list[ExtractedItem],
) -> Path:
    """Create or update a summary page in wiki/sources/ for the ingested source."""
    slug = _slugify(doc.title)
    page_path = kb_path / "wiki" / "sources" / f"{slug}.md"

    refs: list[str] = []
    for item in items:
        subdir = "entities" if item.page_type == "entity" else "concepts"
        refs.append(f"- [[{subdir}/{_slugify(item.name)}|{item.name}]]")

    refs_section = "\n".join(refs) if refs else "*No entities or concepts extracted.*"

    section_lines: list[str] = []
    for s in doc.sections:
        if s.heading:
            section_lines.append(f"- {s.heading}")
    sections_text = "\n".join(section_lines) if section_lines else "*No sections.*"

    content = f"# {doc.title}\n\nSource: `{doc.path.name}`\n\n## Sections\n\n{sections_text}\n\n## Extracted References\n\n{refs_section}\n"

    metadata = default_frontmatter(
        title=doc.title,
        page_type="source",
        tags=_as_str_list(doc.metadata.get("tags", [])),
        confidence=0.6,
        sources=[doc.path.name],
    )

    write_page(page_path, content, metadata)

    # Add typed relationships from source to each extracted item
    for item in items:
        subdir = "entities" if item.page_type == "entity" else "concepts"
        target_rel = f"wiki/{subdir}/{_slugify(item.name)}.md"
        with contextlib.suppress(Exception):
            add_relationship(
                page_path,
                target_rel,
                "references",
                confidence=item.confidence,
                source_doc=doc.path.name,
            )

    return page_path


def _create_item_page(
    kb_path: Path,
    item: ExtractedItem,
    source_title: str,
) -> Path | None:
    """Create a stub wiki page for an entity or concept.

    Returns the page path if created, or None if the page already exists.
    """
    subdir = "entities" if item.page_type == "entity" else "concepts"
    slug = _slugify(item.name)
    page_path = kb_path / "wiki" / subdir / f"{slug}.md"

    if page_path.exists():
        return None

    title = item.name.replace("-", " ").title()
    content = f"# {title}\n\n{item.context}\n\n## Sources\n\n- [[sources/{_slugify(source_title)}|{source_title}]]\n"

    metadata = default_frontmatter(
        title=title,
        page_type=item.page_type,
        confidence=item.confidence,
        sources=[source_title],
    )

    write_page(page_path, content, metadata)

    # Add typed back-reference from item page to source page
    source_rel = f"wiki/sources/{_slugify(source_title)}.md"
    with contextlib.suppress(Exception):
        add_relationship(
            page_path,
            source_rel,
            "references",
            confidence=item.confidence,
            source_doc=source_title,
        )

    return page_path


# ── Main orchestrator ───────────────────────────────────────


def ingest_source(
    source_path: Path,
    kb_path: Path,
    *,
    copy_to_raw: bool = True,
) -> IngestResult:
    """Ingest a source document into the knowledge base.

    Steps:
    1. Copy source to raw/articles/ (unless disabled)
    2. Parse the source markdown
    3. Extract entities and concepts
    4. Detect contradictions with existing pages
    5. Create source summary page in wiki/sources/
    6. Create stub pages for new entities/concepts
    7. Update log and index
    """
    if not source_path.exists():
        msg = f"Source file not found: {source_path}"
        raise FileNotFoundError(msg)
    if not kb_path.exists():
        msg = f"Knowledge base not found: {kb_path}"
        raise FileNotFoundError(msg)

    if copy_to_raw:
        raw_dir = kb_path / "raw" / "articles"
        raw_dir.mkdir(parents=True, exist_ok=True)
        dest = raw_dir / source_path.name
        if not dest.exists():
            shutil.copy2(source_path, dest)

    doc = parse_source(source_path)
    items = extract_items(doc)
    contradictions = detect_contradictions(kb_path, items, source_content=doc.content)

    source_slug = _slugify(doc.title)
    source_existed = (kb_path / "wiki" / "sources" / f"{source_slug}.md").exists()
    source_page = _create_source_page(kb_path, doc, items)

    result = IngestResult(source_page=source_page, contradictions=contradictions)

    if source_existed:
        result.updated_pages.append(source_page)

    for item in items:
        created = _create_item_page(kb_path, item, doc.title)
        if created:
            result.created_pages.append(created)
        else:
            result.skipped.append(item.name)

    # Record contradicts/supersedes relationships for detected contradictions
    for c in contradictions:
        source_rel = f"wiki/sources/{source_slug}.md"
        target_rel = str(c.page_path.relative_to(kb_path))
        with contextlib.suppress(Exception):
            add_relationship(
                source_page,
                target_rel,
                "contradicts",
                confidence=0.7,
                source_doc=doc.path.name,
            )

        # Auto-populate supersedes: new source wins when its items have
        # higher or equal confidence than the existing page.
        try:
            existing_post = read_page(c.page_path)
            existing_conf = float(existing_post.metadata.get("confidence", 0.5))
            # Find the item that triggered this contradiction
            new_conf = existing_conf  # default: tie
            for item in items:
                subdir = "entities" if item.page_type == "entity" else "concepts"
                item_path = kb_path / "wiki" / subdir / f"{_slugify(item.name)}.md"
                if item_path == c.page_path:
                    new_conf = item.confidence
                    break

            if new_conf >= existing_conf:
                # New source wins → source page supersedes old page
                add_relationship(
                    source_page,
                    target_rel,
                    "supersedes",
                    confidence=0.8,
                    source_doc=doc.path.name,
                )
                # Update the losing page's supersedes list
                supersedes_list: list[str] = list(existing_post.metadata.get("supersedes", []))
                if source_rel not in supersedes_list:
                    supersedes_list.append(source_rel)
                    existing_post.metadata["supersedes"] = supersedes_list
                    c.page_path.write_text(frontmatter.dumps(existing_post))
        except Exception:  # noqa: S110 — best-effort
            pass

    n_created = len(result.created_pages)
    append_log(
        kb_path,
        f"ingest {source_path.name}: source page + {n_created} new, {len(contradictions)} contradictions",
    )
    rebuild_index(kb_path)

    # Auto-embed all new/updated pages
    try:
        from llmwiki.vectorize import embed_page

        embed_page(source_page, kb_path)
        for page in result.created_pages:
            embed_page(page, kb_path)
    except Exception:  # noqa: S110 — embedding is best-effort
        pass

    return result
