"""Tests for CLI write and read commands."""

from __future__ import annotations

import os
from pathlib import Path  # noqa: TC003 — used at runtime

import frontmatter
from typer.testing import CliRunner

from llmwiki.cli import app

runner = CliRunner()


class TestCLIWrite:
    """CLI write command tests."""

    def setup_method(self) -> None:
        self._old_env = os.environ.get("LLMWIKI_REGISTRY_PATH")

    def teardown_method(self) -> None:
        if self._old_env is None:
            os.environ.pop("LLMWIKI_REGISTRY_PATH", None)
        else:
            os.environ["LLMWIKI_REGISTRY_PATH"] = self._old_env

    def _create_kb(self, tmp_path: Path) -> Path:
        reg_path = tmp_path / "registry.yaml"
        os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)
        kb_dir = tmp_path / "kb"
        runner.invoke(app, ["kb", "create", "test-kb", "--path", str(kb_dir)])
        return kb_dir

    def test_write_new_page(self, tmp_path: Path) -> None:
        kb_dir = self._create_kb(tmp_path)
        r = runner.invoke(
            app,
            [
                "write",
                "wiki/concepts/caching.md",
                "--content",
                "Caching is important.",
                "--title",
                "Caching",
                "--kb",
                "test-kb",
            ],
        )
        assert r.exit_code == 0, r.output
        assert "Wrote" in r.output

        page = kb_dir / "wiki" / "concepts" / "caching.md"
        assert page.exists()
        post = frontmatter.load(str(page))
        assert post.metadata["title"] == "Caching"
        assert post.content == "Caching is important."

    def test_write_updates_log(self, tmp_path: Path) -> None:
        kb_dir = self._create_kb(tmp_path)
        runner.invoke(
            app,
            ["write", "wiki/concepts/test.md", "--content", "x", "--kb", "test-kb"],
        )
        log = (kb_dir / "log.md").read_text()
        assert "write wiki/concepts/test.md" in log

    def test_write_updates_index(self, tmp_path: Path) -> None:
        kb_dir = self._create_kb(tmp_path)
        runner.invoke(
            app,
            [
                "write",
                "wiki/entities/redis.md",
                "--content",
                "Redis",
                "--title",
                "Redis",
                "--type",
                "entity",
                "--kb",
                "test-kb",
            ],
        )
        index = (kb_dir / "wiki" / "index.md").read_text()
        assert "Redis" in index

    def test_write_with_tags(self, tmp_path: Path) -> None:
        kb_dir = self._create_kb(tmp_path)
        runner.invoke(
            app,
            [
                "write",
                "wiki/concepts/tagged.md",
                "--content",
                "Tagged page.",
                "--tags",
                "infra,cache",
                "--kb",
                "test-kb",
            ],
        )
        post = frontmatter.load(str(kb_dir / "wiki" / "concepts" / "tagged.md"))
        assert post.metadata["tags"] == ["infra", "cache"]


class TestCLIRead:
    """CLI read command tests."""

    def setup_method(self) -> None:
        self._old_env = os.environ.get("LLMWIKI_REGISTRY_PATH")

    def teardown_method(self) -> None:
        if self._old_env is None:
            os.environ.pop("LLMWIKI_REGISTRY_PATH", None)
        else:
            os.environ["LLMWIKI_REGISTRY_PATH"] = self._old_env

    def _create_kb_with_page(self, tmp_path: Path) -> Path:
        reg_path = tmp_path / "registry.yaml"
        os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)
        kb_dir = tmp_path / "kb"
        runner.invoke(app, ["kb", "create", "test-kb", "--path", str(kb_dir)])
        runner.invoke(
            app,
            [
                "write",
                "wiki/concepts/test.md",
                "--content",
                "Test content here.",
                "--title",
                "Test Page",
                "--kb",
                "test-kb",
            ],
        )
        return kb_dir

    def test_read_page(self, tmp_path: Path) -> None:
        self._create_kb_with_page(tmp_path)
        r = runner.invoke(app, ["read", "wiki/concepts/test.md", "--kb", "test-kb"])
        assert r.exit_code == 0, r.output
        assert "Test content here." in r.output

    def test_read_meta_only(self, tmp_path: Path) -> None:
        self._create_kb_with_page(tmp_path)
        r = runner.invoke(app, ["read", "wiki/concepts/test.md", "--kb", "test-kb", "--meta"])
        assert r.exit_code == 0, r.output
        assert "Test Page" in r.output
        assert "concept" in r.output

    def test_read_missing_page(self, tmp_path: Path) -> None:
        reg_path = tmp_path / "registry.yaml"
        os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)
        kb_dir = tmp_path / "kb"
        runner.invoke(app, ["kb", "create", "test-kb", "--path", str(kb_dir)])
        r = runner.invoke(app, ["read", "wiki/nope.md", "--kb", "test-kb"])
        assert r.exit_code == 1
