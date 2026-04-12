"""Functional tests — end-to-end workflows for the knowledge base system.

These tests exercise realistic multi-step scenarios: create → link → info → delete,
multiple KBs, workspace routing, scaffold integrity, and registry persistence.
"""

from __future__ import annotations

import os
from pathlib import Path  # noqa: TC003 — used at runtime

import yaml
from typer.testing import CliRunner

from llmwiki.cli import app
from llmwiki.config import KBEntry, Registry
from llmwiki.kb import create_kb_scaffold, validate_kb

runner = CliRunner()


class TestFullLifecycleCLI:
    """Create → link → info → list → delete via CLI."""

    def setup_method(self) -> None:
        self._old_env = os.environ.get("LLMWIKI_REGISTRY_PATH")

    def teardown_method(self) -> None:
        if self._old_env is None:
            os.environ.pop("LLMWIKI_REGISTRY_PATH", None)
        else:
            os.environ["LLMWIKI_REGISTRY_PATH"] = self._old_env

    def test_full_lifecycle(self, tmp_path: Path) -> None:
        reg = tmp_path / "registry.yaml"
        os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg)
        kb_dir = tmp_path / "my-project"
        ws_dir = tmp_path / "workspace"
        ws_dir.mkdir()

        # 1. Create
        r = runner.invoke(
            app,
            ["kb", "create", "my-project", "--path", str(kb_dir), "--desc", "Functional test"],
        )
        assert r.exit_code == 0, r.output

        # 2. Link workspace
        r = runner.invoke(
            app,
            ["kb", "link", "--workspace", str(ws_dir), "--kb", "my-project"],
        )
        assert r.exit_code == 0, r.output

        # 3. Info shows valid structure + linked workspace
        r = runner.invoke(app, ["kb", "info", "--kb", "my-project"])
        assert r.exit_code == 0, r.output
        assert "my-project" in r.output
        assert "Functional test" in r.output
        assert "valid" in r.output.lower()

        # 4. List shows the KB
        r = runner.invoke(app, ["kb", "list"])
        assert r.exit_code == 0
        assert "my-project" in r.output

        # 5. Delete from registry
        r = runner.invoke(app, ["kb", "delete", "my-project"])
        assert r.exit_code == 0

        # 6. List is empty, but files remain
        r = runner.invoke(app, ["kb", "list"])
        assert "No knowledge bases" in r.output
        assert kb_dir.exists()


class TestMultipleKBsCLI:
    """Manage multiple KBs and verify isolation."""

    def setup_method(self) -> None:
        self._old_env = os.environ.get("LLMWIKI_REGISTRY_PATH")

    def teardown_method(self) -> None:
        if self._old_env is None:
            os.environ.pop("LLMWIKI_REGISTRY_PATH", None)
        else:
            os.environ["LLMWIKI_REGISTRY_PATH"] = self._old_env

    def test_multiple_kbs(self, tmp_path: Path) -> None:
        reg = tmp_path / "registry.yaml"
        os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg)

        # Create three KBs
        for name in ["alpha", "beta", "gamma"]:
            kb_dir = tmp_path / name
            r = runner.invoke(
                app,
                ["kb", "create", name, "--path", str(kb_dir), "--tags", f"{name},test"],
            )
            assert r.exit_code == 0, f"Failed creating {name}: {r.output}"

        # List shows all three
        r = runner.invoke(app, ["kb", "list"])
        assert r.exit_code == 0
        for name in ["alpha", "beta", "gamma"]:
            assert name in r.output

        # Delete one
        r = runner.invoke(app, ["kb", "delete", "beta"])
        assert r.exit_code == 0

        # List shows two
        r = runner.invoke(app, ["kb", "list"])
        assert "alpha" in r.output
        assert "beta" not in r.output
        assert "gamma" in r.output

        # Each KB has its own valid scaffold
        for name in ["alpha", "gamma"]:
            issues = validate_kb(tmp_path / name)
            assert issues == [], f"{name} has issues: {issues}"


class TestWorkspaceRouting:
    """Registry properly routes by workspace path."""

    def test_workspace_match_finds_correct_kb(self, tmp_path: Path) -> None:
        reg = Registry(registry_path=tmp_path / "registry.yaml")
        ws_a = tmp_path / "ws-a"
        ws_b = tmp_path / "ws-b"
        ws_a.mkdir()
        ws_b.mkdir()

        reg.add(KBEntry(name="kb-a", path="/tmp/a", workspaces=[str(ws_a)]))
        reg.add(KBEntry(name="kb-b", path="/tmp/b", workspaces=[str(ws_b)]))

        assert reg.find_by_workspace(str(ws_a)) is not None
        assert reg.find_by_workspace(str(ws_a)).name == "kb-a"  # type: ignore[union-attr]
        assert reg.find_by_workspace(str(ws_b)).name == "kb-b"  # type: ignore[union-attr]

    def test_workspace_no_match_returns_none(self, tmp_path: Path) -> None:
        reg = Registry(registry_path=tmp_path / "registry.yaml")
        reg.add(KBEntry(name="kb-a", path="/tmp/a", workspaces=["/some/path"]))

        assert reg.find_by_workspace(str(tmp_path / "unlinked")) is None

    def test_resolve_priority_name_over_workspace(self, tmp_path: Path) -> None:
        reg = Registry(registry_path=tmp_path / "registry.yaml")
        ws = tmp_path / "shared-ws"
        ws.mkdir()

        reg.add(KBEntry(name="kb-ws", path="/tmp/ws", workspaces=[str(ws)]))
        reg.add(KBEntry(name="kb-explicit", path="/tmp/explicit"))

        # Explicit name wins even when workspace would match another KB
        result = reg.resolve(kb_name="kb-explicit", workspace=str(ws))
        assert result is not None
        assert result.name == "kb-explicit"

    def test_link_then_resolve_via_workspace(self, tmp_path: Path) -> None:
        reg = Registry(registry_path=tmp_path / "registry.yaml")
        ws = tmp_path / "my-workspace"
        ws.mkdir()

        kb_path = tmp_path / "kb"
        create_kb_scaffold(kb_path, "linked-kb")
        entry = KBEntry(name="linked-kb", path=str(kb_path))
        reg.add(entry)

        # Link workspace
        entry.workspaces.append(str(ws.resolve()))
        reg.update(entry)

        # Resolve via workspace
        result = reg.resolve(workspace=str(ws))
        assert result is not None
        assert result.name == "linked-kb"


class TestScaffoldIntegrity:
    """Verify scaffold produces a fully valid, Obsidian-compatible vault."""

    def test_all_directories_exist(self, tmp_path: Path) -> None:
        kb = tmp_path / "integrity-test"
        create_kb_scaffold(kb, "integrity-test")

        expected_dirs = [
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
        for d in expected_dirs:
            assert (kb / d).is_dir(), f"Missing directory: {d}"

    def test_seed_files_have_valid_yaml_frontmatter(self, tmp_path: Path) -> None:
        kb = tmp_path / "frontmatter-test"
        create_kb_scaffold(kb, "fm-test")

        # .schema.md has valid frontmatter
        schema_text = (kb / ".schema.md").read_text()
        assert schema_text.startswith("---")
        # Extract frontmatter between first two ---
        parts = schema_text.split("---", 2)
        fm = yaml.safe_load(parts[1])
        assert fm["title"] == "Schema"

        # wiki/index.md has valid frontmatter
        index_text = (kb / "wiki" / "index.md").read_text()
        parts = index_text.split("---", 2)
        fm = yaml.safe_load(parts[1])
        assert fm["title"] == "Index"

        # log.md has valid frontmatter
        log_text = (kb / "log.md").read_text()
        parts = log_text.split("---", 2)
        fm = yaml.safe_load(parts[1])
        assert fm["title"] == "Log"

    def test_llmwiki_yaml_roundtrips(self, tmp_path: Path) -> None:
        kb = tmp_path / "yaml-test"
        create_kb_scaffold(kb, "yaml-test", "A description", ["tag-a", "tag-b"])

        meta = yaml.safe_load((kb / ".llmwiki.yaml").read_text())
        assert meta == {
            "name": "yaml-test",
            "description": "A description",
            "tags": ["tag-a", "tag-b"],
        }

    def test_scaffold_is_obsidian_compatible(self, tmp_path: Path) -> None:
        """Obsidian needs: .obsidian/ dir, .md files, wikilink references."""
        kb = tmp_path / "obsidian-test"
        create_kb_scaffold(kb, "obsidian-test")

        assert (kb / ".obsidian").is_dir()
        # Schema mentions wikilinks
        schema = (kb / ".schema.md").read_text()
        assert "wikilinks" in schema.lower() or "[[" in schema

    def test_validate_after_partial_damage(self, tmp_path: Path) -> None:
        kb = tmp_path / "damaged"
        create_kb_scaffold(kb, "damaged")
        assert validate_kb(kb) == []

        # Remove a required file
        (kb / ".schema.md").unlink()
        issues = validate_kb(kb)
        assert any(".schema.md" in i for i in issues)

        # Remove a required directory
        import shutil

        shutil.rmtree(kb / "sessions")
        issues = validate_kb(kb)
        assert any("sessions" in i for i in issues)


class TestRegistryPersistence:
    """Registry survives reload and concurrent-like access patterns."""

    def test_multiple_adds_persist_across_reloads(self, tmp_path: Path) -> None:
        reg_path = tmp_path / "registry.yaml"

        # First session: add two KBs
        reg1 = Registry(registry_path=reg_path)
        reg1.add(KBEntry(name="first", path="/tmp/first"))
        reg1.add(KBEntry(name="second", path="/tmp/second", tags=["t1", "t2"]))

        # Second session: verify and add one more
        reg2 = Registry(registry_path=reg_path)
        assert len(reg2.list_entries()) == 2
        reg2.add(KBEntry(name="third", path="/tmp/third"))

        # Third session: all three present
        reg3 = Registry(registry_path=reg_path)
        assert len(reg3.list_entries()) == 3
        assert reg3.get("second") is not None
        assert reg3.get("second").tags == ["t1", "t2"]  # type: ignore[union-attr]

    def test_update_persists(self, tmp_path: Path) -> None:
        reg_path = tmp_path / "registry.yaml"

        reg1 = Registry(registry_path=reg_path)
        reg1.add(KBEntry(name="updatable", path="/tmp/updatable"))

        # Update in a new session
        reg2 = Registry(registry_path=reg_path)
        entry = reg2.get("updatable")
        assert entry is not None
        entry.description = "now described"
        entry.workspaces.append("/dev/project")
        reg2.update(entry)

        # Verify in yet another session
        reg3 = Registry(registry_path=reg_path)
        e = reg3.get("updatable")
        assert e is not None
        assert e.description == "now described"
        assert "/dev/project" in e.workspaces

    def test_registry_yaml_is_human_readable(self, tmp_path: Path) -> None:
        reg_path = tmp_path / "registry.yaml"
        reg = Registry(registry_path=reg_path)
        reg.add(
            KBEntry(
                name="readable",
                path="/tmp/readable",
                description="Human readable test",
                tags=["test"],
                workspaces=["/dev/workspace"],
            )
        )

        raw_text = reg_path.read_text()
        # Should be valid YAML
        data = yaml.safe_load(raw_text)
        assert "knowledge_bases" in data
        # Should be readable (not flow style with {})
        assert "{" not in raw_text or "}" not in raw_text


class TestCLICreateWithTags:
    """Verify tag parsing works end-to-end through CLI."""

    def setup_method(self) -> None:
        self._old_env = os.environ.get("LLMWIKI_REGISTRY_PATH")

    def teardown_method(self) -> None:
        if self._old_env is None:
            os.environ.pop("LLMWIKI_REGISTRY_PATH", None)
        else:
            os.environ["LLMWIKI_REGISTRY_PATH"] = self._old_env

    def test_tags_parsed_and_stored(self, tmp_path: Path) -> None:
        reg_path = tmp_path / "registry.yaml"
        os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

        kb_dir = tmp_path / "tagged-kb"
        r = runner.invoke(
            app,
            [
                "kb",
                "create",
                "tagged",
                "--path",
                str(kb_dir),
                "--tags",
                "ml, research, papers",
            ],
        )
        assert r.exit_code == 0, r.output

        # Verify in registry
        reg = Registry(registry_path=reg_path)
        entry = reg.get("tagged")
        assert entry is not None
        assert entry.tags == ["ml", "research", "papers"]

        # Verify in .llmwiki.yaml
        meta = yaml.safe_load((kb_dir / ".llmwiki.yaml").read_text())
        assert meta["tags"] == ["ml", "research", "papers"]


class TestCLILinkAutoSelectSingleKB:
    """When only one KB exists, link auto-selects it without prompting."""

    def setup_method(self) -> None:
        self._old_env = os.environ.get("LLMWIKI_REGISTRY_PATH")

    def teardown_method(self) -> None:
        if self._old_env is None:
            os.environ.pop("LLMWIKI_REGISTRY_PATH", None)
        else:
            os.environ["LLMWIKI_REGISTRY_PATH"] = self._old_env

    def test_auto_select_single_kb(self, tmp_path: Path) -> None:
        reg_path = tmp_path / "registry.yaml"
        os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

        kb_dir = tmp_path / "only-kb"
        ws_dir = tmp_path / "ws"
        ws_dir.mkdir()

        runner.invoke(app, ["kb", "create", "only-kb", "--path", str(kb_dir)])

        # Link without --kb flag; should auto-select since only one KB exists
        r = runner.invoke(app, ["kb", "link", "--workspace", str(ws_dir)])
        assert r.exit_code == 0, r.output
        assert "Linked" in r.output
        assert "only-kb" in r.output


class TestCLIDuplicateCreateFails:
    """Creating a KB with the same name twice should fail."""

    def setup_method(self) -> None:
        self._old_env = os.environ.get("LLMWIKI_REGISTRY_PATH")

    def teardown_method(self) -> None:
        if self._old_env is None:
            os.environ.pop("LLMWIKI_REGISTRY_PATH", None)
        else:
            os.environ["LLMWIKI_REGISTRY_PATH"] = self._old_env

    def test_duplicate_name_rejected(self, tmp_path: Path) -> None:
        reg_path = tmp_path / "registry.yaml"
        os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

        kb_dir1 = tmp_path / "kb1"
        kb_dir2 = tmp_path / "kb2"

        r = runner.invoke(app, ["kb", "create", "dup", "--path", str(kb_dir1)])
        assert r.exit_code == 0

        r = runner.invoke(app, ["kb", "create", "dup", "--path", str(kb_dir2)])
        assert r.exit_code != 0


class TestLinkIdempotent:
    """Linking the same workspace twice should not duplicate entries."""

    def setup_method(self) -> None:
        self._old_env = os.environ.get("LLMWIKI_REGISTRY_PATH")

    def teardown_method(self) -> None:
        if self._old_env is None:
            os.environ.pop("LLMWIKI_REGISTRY_PATH", None)
        else:
            os.environ["LLMWIKI_REGISTRY_PATH"] = self._old_env

    def test_link_idempotent(self, tmp_path: Path) -> None:
        reg_path = tmp_path / "registry.yaml"
        os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

        kb_dir = tmp_path / "idem-kb"
        ws_dir = tmp_path / "idem-ws"
        ws_dir.mkdir()

        runner.invoke(app, ["kb", "create", "idem-kb", "--path", str(kb_dir)])
        runner.invoke(app, ["kb", "link", "--workspace", str(ws_dir), "--kb", "idem-kb"])
        runner.invoke(app, ["kb", "link", "--workspace", str(ws_dir), "--kb", "idem-kb"])

        reg = Registry(registry_path=reg_path)
        entry = reg.get("idem-kb")
        assert entry is not None
        ws_resolved = str(ws_dir.resolve())
        assert entry.workspaces.count(ws_resolved) == 1
