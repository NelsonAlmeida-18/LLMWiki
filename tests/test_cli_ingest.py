"""Tests for CLI ingest command."""

from __future__ import annotations

import os
from pathlib import Path  # noqa: TC003 — used at runtime

from typer.testing import CliRunner

from llmwiki.cli import app

runner = CliRunner()


class TestCLIIngest:
    """CLI ingest command tests."""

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

    def test_ingest_basic(self, tmp_path: Path) -> None:
        kb_dir = self._create_kb(tmp_path)
        source = tmp_path / "article.md"
        source.write_text("---\ntitle: Test Article\n---\n# Test Article\n\nContent.")

        r = runner.invoke(app, ["ingest", str(source), "--kb", "test-kb"])
        assert r.exit_code == 0, r.output
        assert "Ingested" in r.output
        assert "Source page" in r.output

        source_page = kb_dir / "wiki" / "sources" / "test-article.md"
        assert source_page.exists()

    def test_ingest_with_entities(self, tmp_path: Path) -> None:
        self._create_kb(tmp_path)
        source = tmp_path / "redis.md"
        source.write_text(
            "---\ntitle: Redis Guide\n"
            "entities: [Redis, Valkey]\n---\n"
            "# Redis Guide\n\nAll about Redis."
        )

        r = runner.invoke(app, ["ingest", str(source), "--kb", "test-kb"])
        assert r.exit_code == 0, r.output
        assert "Created" in r.output

    def test_ingest_no_copy(self, tmp_path: Path) -> None:
        kb_dir = self._create_kb(tmp_path)
        source = tmp_path / "article.md"
        source.write_text("# Simple\n\nText.")

        r = runner.invoke(app, ["ingest", str(source), "--kb", "test-kb", "--no-copy"])
        assert r.exit_code == 0, r.output

        raw_copy = kb_dir / "raw" / "articles" / "article.md"
        assert not raw_copy.exists()

    def test_ingest_missing_source(self, tmp_path: Path) -> None:
        self._create_kb(tmp_path)
        r = runner.invoke(app, ["ingest", str(tmp_path / "nope.md"), "--kb", "test-kb"])
        assert r.exit_code == 1
        assert "not found" in r.output

    def test_ingest_shows_contradictions(self, tmp_path: Path) -> None:
        kb_dir = self._create_kb(tmp_path)

        from llmwiki.wiki import default_frontmatter, write_page

        page = kb_dir / "wiki" / "entities" / "redis.md"
        write_page(page, "Redis", default_frontmatter("Redis", "entity", confidence=0.9))

        source = tmp_path / "redis.md"
        source.write_text(
            "---\ntitle: Redis Notes\nentities: [Redis]\n---\n# Redis Notes\n\nRedis info."
        )

        r = runner.invoke(app, ["ingest", str(source), "--kb", "test-kb"])
        assert r.exit_code == 0, r.output
        assert "Contradiction" in r.output or "Skipped" in r.output
