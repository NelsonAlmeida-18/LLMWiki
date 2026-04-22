"""Cross-KB federation — entity deduplication, scope filtering, and contradiction detection."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import frontmatter

# ── Data types ──────────────────────────────────────────────


@dataclass
class DuplicateEntity:
    """A potential duplicate entity across knowledge bases."""

    name: str
    occurrences: list[EntityOccurrence] = field(default_factory=list)


@dataclass
class EntityOccurrence:
    """Where an entity page lives."""

    kb_name: str
    page_path: str  # relative to KB root
    title: str
    page_type: str
    confidence: float


@dataclass
class CrossKBContradiction:
    """A conflicting claim between two knowledge bases."""

    entity: str
    field: str
    kb_a: str
    value_a: str
    kb_b: str
    value_b: str


# ── Helpers ─────────────────────────────────────────────────


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _collect_entities(kb_path: Path) -> list[dict[str, object]]:
    """Collect all entity and concept pages from a KB."""
    wiki_dir = kb_path / "wiki"
    pages: list[dict[str, object]] = []
    if not wiki_dir.exists():
        return pages
    for md_file in sorted(wiki_dir.rglob("*.md")):
        if md_file.name == "index.md":
            continue
        try:
            post = frontmatter.load(str(md_file))
            page_type = str(post.metadata.get("type", "unknown"))
            if page_type not in ("entity", "concept"):
                continue
            pages.append(
                {
                    "page_path": str(md_file.relative_to(kb_path)),
                    "title": str(post.metadata.get("title", md_file.stem)),
                    "type": page_type,
                    "confidence": float(post.metadata.get("confidence", 0.5)),
                    "scope": str(post.metadata.get("scope", "shared")),
                    "tags": list(post.metadata.get("tags", [])),
                    "content": post.content,
                }
            )
        except Exception:  # noqa: S112 — skip malformed
            continue
    return pages


# ── Cross-KB entity deduplication ───────────────────────────


def detect_duplicates(
    registry: object,
    *,
    kb_names: list[str] | None = None,
) -> list[DuplicateEntity]:
    """Detect potential duplicate entities across knowledge bases.

    Matching is based on slug-normalized titles: two pages in different KBs
    with the same slug (e.g. ``redis`` and ``Redis``) are flagged.
    """
    entries = registry.list_entries()  # type: ignore[union-attr]
    if kb_names is not None:
        entries = [e for e in entries if e.name in kb_names]

    # slug → list of occurrences
    slug_map: dict[str, list[EntityOccurrence]] = {}
    for entry in entries:
        kb_path = Path(entry.path)
        if not kb_path.exists():
            continue
        for page in _collect_entities(kb_path):
            slug = _slugify(str(page["title"]))
            occ = EntityOccurrence(
                kb_name=entry.name,
                page_path=str(page["page_path"]),
                title=str(page["title"]),
                page_type=str(page["type"]),
                confidence=float(page.get("confidence", 0.5)),  # type: ignore[arg-type]
            )
            slug_map.setdefault(slug, []).append(occ)

    # Only keep slugs that appear in 2+ distinct KBs
    duplicates: list[DuplicateEntity] = []
    for slug, occs in sorted(slug_map.items()):
        kb_set = {o.kb_name for o in occs}
        if len(kb_set) >= 2:
            duplicates.append(DuplicateEntity(name=slug, occurrences=occs))

    return duplicates


# ── Cross-KB contradiction detection ───────────────────────


_COMPARABLE_FIELDS = ("type", "confidence")


def detect_cross_kb_contradictions(
    registry: object,
    *,
    kb_names: list[str] | None = None,
) -> list[CrossKBContradiction]:
    """Detect conflicting metadata for the same entity across KBs.

    Compares ``type`` and ``confidence`` of pages whose slug-normalized
    titles match across different knowledge bases.
    """
    entries = registry.list_entries()  # type: ignore[union-attr]
    if kb_names is not None:
        entries = [e for e in entries if e.name in kb_names]

    # Collect per-slug, per-KB metadata
    slug_data: dict[str, list[tuple[str, dict[str, object]]]] = {}
    for entry in entries:
        kb_path = Path(entry.path)
        if not kb_path.exists():
            continue
        for page in _collect_entities(kb_path):
            slug = _slugify(str(page["title"]))
            slug_data.setdefault(slug, []).append((entry.name, page))

    contradictions: list[CrossKBContradiction] = []
    for slug, items in sorted(slug_data.items()):
        # Only compare across different KBs
        kb_groups: dict[str, dict[str, object]] = {}
        for kb_name, page in items:
            if kb_name not in kb_groups:
                kb_groups[kb_name] = page

        if len(kb_groups) < 2:
            continue

        kb_list = list(kb_groups.items())
        for i in range(len(kb_list)):
            for j in range(i + 1, len(kb_list)):
                kb_a, page_a = kb_list[i]
                kb_b, page_b = kb_list[j]
                for fld in _COMPARABLE_FIELDS:
                    val_a = str(page_a.get(fld, ""))
                    val_b = str(page_b.get(fld, ""))
                    if val_a and val_b and val_a != val_b:
                        contradictions.append(
                            CrossKBContradiction(
                                entity=slug,
                                field=fld,
                                kb_a=kb_a,
                                value_a=val_a,
                                kb_b=kb_b,
                                value_b=val_b,
                            )
                        )

    return contradictions
