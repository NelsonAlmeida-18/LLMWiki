"""Embedding pipeline: chunk wiki pages, embed with sentence-transformers, store in ChromaDB.

Design notes (MemPalace lessons applied):
- Lazy imports for heavy deps (chromadb, sentence_transformers) to keep CLI fast
- Deterministic chunk IDs (page_path::index) for idempotent upserts
- Section-aware chunking that respects markdown structure
- Rich metadata per chunk for filtered search
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path  # noqa: TC003 — used at runtime

import frontmatter

# ── Chunking ────────────────────────────────────────────────

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)

# Rough approximation: 1 token ≈ 4 chars for English text
_DEFAULT_MAX_CHARS = 2000  # ~500 tokens
_DEFAULT_OVERLAP_CHARS = 200  # ~50 tokens


@dataclass
class Chunk:
    """A text chunk with metadata for embedding."""

    chunk_id: str
    text: str
    source_page: str  # relative path, e.g. "wiki/concepts/caching.md"
    section: str  # heading or ""
    page_type: str
    page_title: str
    confidence: float
    updated: str


def _make_chunk_id(page_rel: str, index: int) -> str:
    """Deterministic chunk ID for idempotent upserts."""
    return f"{page_rel}::{index}"


def chunk_page(
    page_path: Path,
    kb_path: Path,
    *,
    max_chars: int = _DEFAULT_MAX_CHARS,
    overlap: int = _DEFAULT_OVERLAP_CHARS,
) -> list[Chunk]:
    """Chunk a wiki page into embeddable pieces.

    Strategy: split by markdown headings, then subdivide large sections.
    """
    if not page_path.exists():
        return []

    post = frontmatter.load(str(page_path))
    meta = post.metadata
    page_rel = str(page_path.relative_to(kb_path))
    page_type = str(meta.get("type", "unknown"))
    page_title = str(meta.get("title", page_path.stem))
    confidence = float(meta.get("confidence", 0.5))
    updated = str(meta.get("updated", ""))

    sections = _split_by_headings(post.content)
    chunks: list[Chunk] = []
    idx = 0

    for heading, body in sections:
        # Prepend heading to body for context
        text = f"# {heading}\n\n{body}" if heading else body
        if not text.strip():
            continue

        if len(text) <= max_chars:
            chunks.append(
                Chunk(
                    chunk_id=_make_chunk_id(page_rel, idx),
                    text=text.strip(),
                    source_page=page_rel,
                    section=heading,
                    page_type=page_type,
                    page_title=page_title,
                    confidence=confidence,
                    updated=updated,
                )
            )
            idx += 1
        else:
            for sub in _split_long_text(text, max_chars, overlap):
                chunks.append(
                    Chunk(
                        chunk_id=_make_chunk_id(page_rel, idx),
                        text=sub.strip(),
                        source_page=page_rel,
                        section=heading,
                        page_type=page_type,
                        page_title=page_title,
                        confidence=confidence,
                        updated=updated,
                    )
                )
                idx += 1

    return chunks


def _split_by_headings(text: str) -> list[tuple[str, str]]:
    """Split markdown into (heading, body) pairs."""
    headings = list(_HEADING_RE.finditer(text))
    if not headings:
        return [("", text)]

    result: list[tuple[str, str]] = []
    pre = text[: headings[0].start()].strip()
    if pre:
        result.append(("", pre))

    for i, match in enumerate(headings):
        heading = match.group(2).strip()
        start = match.end()
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        body = text[start:end].strip()
        result.append((heading, body))

    return result


def _split_long_text(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split long text into overlapping windows, breaking at paragraph boundaries."""
    paragraphs = re.split(r"\n\n+", text)
    pieces: list[str] = []
    current: list[str] = []
    current_len = 0

    for para in paragraphs:
        para_len = len(para)
        if current_len + para_len > max_chars and current:
            pieces.append("\n\n".join(current))
            # Keep last paragraph(s) for overlap
            overlap_parts: list[str] = []
            overlap_len = 0
            for p in reversed(current):
                if overlap_len + len(p) > overlap:
                    break
                overlap_parts.insert(0, p)
                overlap_len += len(p)
            current = overlap_parts
            current_len = overlap_len

        current.append(para)
        current_len += para_len

    if current:
        pieces.append("\n\n".join(current))

    return pieces


# ── ChromaDB interface ──────────────────────────────────────

# Lazy-loaded singleton to avoid import cost at CLI startup
_model_cache: dict[str, object] = {}


def _get_embedding_fn(model_name: str = "all-MiniLM-L6-v2") -> object:
    """Lazy-load sentence-transformers embedding function for ChromaDB."""
    if model_name not in _model_cache:
        from chromadb.utils import embedding_functions

        _model_cache[model_name] = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=model_name
        )
    return _model_cache[model_name]


def _get_collection(kb_path: Path, model_name: str = "all-MiniLM-L6-v2"):  # type: ignore[no-untyped-def]
    """Get or create the ChromaDB collection for a KB."""
    import chromadb

    persist_dir = str(kb_path / ".vector")
    client = chromadb.PersistentClient(path=persist_dir)
    ef = _get_embedding_fn(model_name)
    return client.get_or_create_collection(
        name="wiki",
        embedding_function=ef,
        metadata={"hnsw:space": "cosine"},
    )


def embed_page(page_path: Path, kb_path: Path) -> int:
    """Chunk and embed a single wiki page. Returns number of chunks upserted."""
    chunks = chunk_page(page_path, kb_path)
    if not chunks:
        return 0

    collection = _get_collection(kb_path)
    page_rel = str(page_path.relative_to(kb_path))

    # Delete old chunks for this page before upserting new ones
    existing = collection.get(where={"source_page": page_rel})
    if existing["ids"]:
        collection.delete(ids=existing["ids"])

    collection.upsert(
        ids=[c.chunk_id for c in chunks],
        documents=[c.text for c in chunks],
        metadatas=[
            {
                "source_page": c.source_page,
                "section": c.section,
                "page_type": c.page_type,
                "page_title": c.page_title,
                "confidence": c.confidence,
                "updated": c.updated,
            }
            for c in chunks
        ],
    )
    return len(chunks)


def embed_all(kb_path: Path) -> int:
    """Rebuild the entire vector store from all wiki pages. Returns total chunks."""
    wiki_dir = kb_path / "wiki"
    if not wiki_dir.exists():
        return 0

    # Clear existing collection
    collection = _get_collection(kb_path)
    existing = collection.get()
    if existing["ids"]:
        collection.delete(ids=existing["ids"])

    total = 0
    for md_file in sorted(wiki_dir.rglob("*.md")):
        if md_file.name == "index.md":
            continue
        chunks = chunk_page(md_file, kb_path)
        if not chunks:
            continue
        collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[
                {
                    "source_page": c.source_page,
                    "section": c.section,
                    "page_type": c.page_type,
                    "page_title": c.page_title,
                    "confidence": c.confidence,
                    "updated": c.updated,
                }
                for c in chunks
            ],
        )
        total += len(chunks)

    return total
