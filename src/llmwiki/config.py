"""Configuration and registry management."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from collections.abc import Sequence

_DEFAULT_REGISTRY_DIR = Path.home() / ".llmwiki"
_DEFAULT_REGISTRY_FILE = _DEFAULT_REGISTRY_DIR / "registry.yaml"


@dataclass
class KBEntry:
    """A single knowledge base entry in the registry."""

    name: str
    path: str
    description: str = ""
    workspaces: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    related_kbs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "path": self.path,
            "description": self.description,
            "workspaces": self.workspaces,
            "tags": self.tags,
            "related_kbs": self.related_kbs,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> KBEntry:
        raw_ws = data.get("workspaces")
        raw_tags = data.get("tags")
        raw_related = data.get("related_kbs")
        return cls(
            name=str(data.get("name", "")),
            path=str(data.get("path", "")),
            description=str(data.get("description", "")),
            workspaces=[str(w) for w in raw_ws] if isinstance(raw_ws, list) else [],
            tags=[str(t) for t in raw_tags] if isinstance(raw_tags, list) else [],
            related_kbs=[str(r) for r in raw_related] if isinstance(raw_related, list) else [],
        )


class Registry:
    """Manages the central KB registry at ~/.llmwiki/registry.yaml."""

    def __init__(self, registry_path: Path | None = None) -> None:
        self._path = registry_path or _DEFAULT_REGISTRY_FILE
        self._entries: list[KBEntry] = []
        self._load()

    @property
    def path(self) -> Path:
        return self._path

    def _load(self) -> None:
        if not self._path.exists():
            self._entries = []
            return
        raw = yaml.safe_load(self._path.read_text()) or {}
        kb_list = raw.get("knowledge_bases", [])
        if not isinstance(kb_list, list):
            msg = f"Expected 'knowledge_bases' to be a list, got {type(kb_list).__name__}"
            raise TypeError(msg)
        self._entries = [KBEntry.from_dict(kb) for kb in kb_list]

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        data = {"knowledge_bases": [e.to_dict() for e in self._entries]}
        self._path.write_text(yaml.dump(data, default_flow_style=False, sort_keys=False))

    def list_entries(self) -> list[KBEntry]:
        return list(self._entries)

    def get(self, name: str) -> KBEntry | None:
        for entry in self._entries:
            if entry.name == name:
                return entry
        return None

    def add(self, entry: KBEntry) -> None:
        if self.get(entry.name) is not None:
            msg = f"Knowledge base '{entry.name}' already exists"
            raise ValueError(msg)
        self._entries.append(entry)
        self._save()

    def remove(self, name: str) -> KBEntry:
        entry = self.get(name)
        if entry is None:
            msg = f"Knowledge base '{name}' not found"
            raise KeyError(msg)
        self._entries.remove(entry)
        self._save()
        return entry

    def update(self, entry: KBEntry) -> None:
        for i, existing in enumerate(self._entries):
            if existing.name == entry.name:
                self._entries[i] = entry
                self._save()
                return
        msg = f"Knowledge base '{entry.name}' not found"
        raise KeyError(msg)

    def find_by_workspace(self, workspace: str) -> KBEntry | None:
        """Find a KB whose workspaces list contains the given path."""
        workspace_resolved = str(Path(workspace).resolve())
        for entry in self._entries:
            for ws in entry.workspaces:
                if str(Path(ws).resolve()) == workspace_resolved:
                    return entry
        return None

    def resolve(
        self,
        kb_name: str | None = None,
        workspace: str | None = None,
    ) -> KBEntry | None:
        """Resolve a KB: explicit name → workspace match → None."""
        if kb_name:
            return self.get(kb_name)
        if workspace:
            return self.find_by_workspace(workspace)
        return None

    def names(self) -> Sequence[str]:
        return [e.name for e in self._entries]
