"""Hardened tests for config.py — edge cases, corrupted data, boundary conditions."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003 — used at runtime

import pytest

from llmwiki.config import KBEntry, Registry

# ── KBEntry.from_dict edge cases ─────────────────────────────


class TestKBEntryFromDict:
    def test_empty_dict(self) -> None:
        entry = KBEntry.from_dict({})
        assert entry.name == ""
        assert entry.path == ""
        assert entry.description == ""
        assert entry.workspaces == []
        assert entry.tags == []

    def test_none_values(self) -> None:
        entry = KBEntry.from_dict({"name": None, "path": None, "description": None})
        assert entry.name == "None"
        assert entry.path == "None"

    def test_numeric_values(self) -> None:
        entry = KBEntry.from_dict({"name": 42, "path": 99})
        assert entry.name == "42"
        assert entry.path == "99"

    def test_workspaces_not_a_list(self) -> None:
        entry = KBEntry.from_dict({"name": "x", "path": "/x", "workspaces": "not-a-list"})
        assert entry.workspaces == []

    def test_tags_not_a_list(self) -> None:
        entry = KBEntry.from_dict({"name": "x", "path": "/x", "tags": 123})
        assert entry.tags == []

    def test_extra_keys_ignored(self) -> None:
        entry = KBEntry.from_dict({"name": "x", "path": "/x", "unknown_key": "val"})
        assert entry.name == "x"

    def test_mixed_type_list_elements(self) -> None:
        entry = KBEntry.from_dict({"name": "x", "path": "/x", "tags": [1, "b", None, True]})
        assert entry.tags == ["1", "b", "None", "True"]


# ── Registry.path property ───────────────────────────────────


def test_registry_path_property(tmp_path: Path) -> None:
    reg_path = tmp_path / "registry.yaml"
    reg = Registry(registry_path=reg_path)
    assert reg.path == reg_path


def test_registry_default_path() -> None:
    reg = Registry()
    assert reg.path.name == "registry.yaml"
    assert ".llmwiki" in str(reg.path)


# ── Registry._load with corrupted data ──────────────────────


def test_load_empty_file(tmp_path: Path) -> None:
    reg_path = tmp_path / "registry.yaml"
    reg_path.write_text("")
    reg = Registry(registry_path=reg_path)
    assert reg.list_entries() == []


def test_load_yaml_none(tmp_path: Path) -> None:
    reg_path = tmp_path / "registry.yaml"
    reg_path.write_text("---\n")
    reg = Registry(registry_path=reg_path)
    assert reg.list_entries() == []


def test_load_yaml_missing_knowledge_bases_key(tmp_path: Path) -> None:
    reg_path = tmp_path / "registry.yaml"
    reg_path.write_text("some_other_key: true\n")
    reg = Registry(registry_path=reg_path)
    assert reg.list_entries() == []


def test_load_invalid_yaml(tmp_path: Path) -> None:
    reg_path = tmp_path / "registry.yaml"
    reg_path.write_text("{{{{invalid yaml!!!!")
    with pytest.raises(Exception):  # noqa: B017
        Registry(registry_path=reg_path)


def test_load_yaml_knowledge_bases_not_list(tmp_path: Path) -> None:
    reg_path = tmp_path / "registry.yaml"
    reg_path.write_text("knowledge_bases: not-a-list\n")
    with pytest.raises(TypeError):
        Registry(registry_path=reg_path)


def test_load_yaml_entries_with_missing_fields(tmp_path: Path) -> None:
    reg_path = tmp_path / "registry.yaml"
    reg_path.write_text("knowledge_bases:\n  - name: partial\n")
    reg = Registry(registry_path=reg_path)
    entries = reg.list_entries()
    assert len(entries) == 1
    assert entries[0].name == "partial"
    assert entries[0].path == ""


# ── Registry.resolve edge cases ──────────────────────────────


def test_resolve_nonexistent_name(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="exists", path="/tmp/exists"))
    assert reg.resolve(kb_name="ghost") is None


def test_resolve_both_none(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    assert reg.resolve(kb_name=None, workspace=None) is None


def test_resolve_workspace_not_linked(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="kb", path="/tmp/kb"))
    assert reg.resolve(workspace="/some/random/path") is None


# ── Registry add/remove/update boundary conditions ──────────


def test_add_with_empty_name(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="", path="/tmp/empty-name"))
    assert reg.get("") is not None


def test_add_many_entries(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    for i in range(50):
        reg.add(KBEntry(name=f"kb-{i}", path=f"/tmp/kb-{i}"))
    assert len(reg.list_entries()) == 50
    assert reg.get("kb-49") is not None


def test_remove_and_re_add(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="cycle", path="/tmp/a"))
    reg.remove("cycle")
    reg.add(KBEntry(name="cycle", path="/tmp/b"))
    entry = reg.get("cycle")
    assert entry is not None
    assert entry.path == "/tmp/b"


def test_update_preserves_order(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="first", path="/tmp/a"))
    reg.add(KBEntry(name="second", path="/tmp/b"))
    reg.add(KBEntry(name="third", path="/tmp/c"))
    reg.update(KBEntry(name="second", path="/tmp/b", description="updated"))
    names = list(reg.names())
    assert names == ["first", "second", "third"]


# ── Persistence ──────────────────────────────────────────────


def test_persistence_survives_reload(tmp_path: Path) -> None:
    reg_path = tmp_path / "registry.yaml"
    reg1 = Registry(registry_path=reg_path)
    reg1.add(KBEntry(name="a", path="/a", description="desc-a", tags=["t1"]))
    reg1.add(KBEntry(name="b", path="/b", workspaces=["/ws1", "/ws2"]))

    reg2 = Registry(registry_path=reg_path)
    assert len(reg2.list_entries()) == 2
    entry_b = reg2.get("b")
    assert entry_b is not None
    assert entry_b.workspaces == ["/ws1", "/ws2"]


def test_registry_creates_parent_dirs(tmp_path: Path) -> None:
    deep_path = tmp_path / "deep" / "nested" / "dir" / "registry.yaml"
    reg = Registry(registry_path=deep_path)
    reg.add(KBEntry(name="deep", path="/tmp/deep"))
    assert deep_path.exists()
