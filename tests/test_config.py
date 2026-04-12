"""Tests for config.py — registry CRUD and KB routing."""

from pathlib import Path

import pytest

from llmwiki.config import KBEntry, Registry


def test_empty_registry(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    assert reg.list_entries() == []
    assert reg.get("nope") is None


def test_add_and_get(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    entry = KBEntry(name="test-kb", path="/tmp/kb", description="Test")
    reg.add(entry)

    assert reg.get("test-kb") is not None
    assert reg.get("test-kb") == entry
    assert len(reg.list_entries()) == 1


def test_add_duplicate_raises(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="dup", path="/tmp/dup"))
    with pytest.raises(ValueError, match="already exists"):
        reg.add(KBEntry(name="dup", path="/tmp/dup2"))


def test_remove(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="rm-me", path="/tmp/rm"))
    removed = reg.remove("rm-me")
    assert removed.name == "rm-me"
    assert reg.get("rm-me") is None


def test_remove_missing_raises(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    with pytest.raises(KeyError, match="not found"):
        reg.remove("ghost")


def test_update(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="upd", path="/tmp/upd"))
    updated = KBEntry(name="upd", path="/tmp/upd", description="updated")
    reg.update(updated)
    assert reg.get("upd") is not None
    assert reg.get("upd").description == "updated"  # type: ignore[union-attr]


def test_update_missing_raises(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    with pytest.raises(KeyError, match="not found"):
        reg.update(KBEntry(name="nope", path="/tmp/nope"))


def test_persistence(tmp_path: Path) -> None:
    path = tmp_path / "registry.yaml"
    reg1 = Registry(registry_path=path)
    reg1.add(KBEntry(name="persist", path="/tmp/persist", tags=["a", "b"]))

    # Load fresh from disk
    reg2 = Registry(registry_path=path)
    entry = reg2.get("persist")
    assert entry is not None
    assert entry.tags == ["a", "b"]


def test_find_by_workspace(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="ws-kb", path="/tmp/ws", workspaces=["/dev/project"]))

    assert reg.find_by_workspace("/dev/project") is not None
    assert reg.find_by_workspace("/dev/other") is None


def test_resolve_explicit_name(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="explicit", path="/tmp/explicit"))

    result = reg.resolve(kb_name="explicit")
    assert result is not None
    assert result.name == "explicit"


def test_resolve_workspace(tmp_path: Path) -> None:
    ws = tmp_path / "myworkspace"
    ws.mkdir()
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="ws-resolve", path="/tmp/ws", workspaces=[str(ws)]))

    result = reg.resolve(workspace=str(ws))
    assert result is not None
    assert result.name == "ws-resolve"


def test_resolve_name_over_workspace(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="a", path="/tmp/a", workspaces=[str(ws)]))
    reg.add(KBEntry(name="b", path="/tmp/b"))

    # Explicit name wins over workspace match
    result = reg.resolve(kb_name="b", workspace=str(ws))
    assert result is not None
    assert result.name == "b"


def test_resolve_none(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    assert reg.resolve() is None


def test_names(tmp_path: Path) -> None:
    reg = Registry(registry_path=tmp_path / "registry.yaml")
    reg.add(KBEntry(name="alpha", path="/tmp/a"))
    reg.add(KBEntry(name="beta", path="/tmp/b"))
    assert list(reg.names()) == ["alpha", "beta"]


def test_kb_entry_roundtrip() -> None:
    entry = KBEntry(
        name="test",
        path="/tmp/test",
        description="desc",
        workspaces=["/ws"],
        tags=["t1"],
    )
    d = entry.to_dict()
    restored = KBEntry.from_dict(d)
    assert restored == entry
