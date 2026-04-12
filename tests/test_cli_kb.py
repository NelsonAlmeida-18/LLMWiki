"""Tests for CLI kb subcommands."""

from pathlib import Path

from typer.testing import CliRunner

from llmwiki.cli import app

runner = CliRunner()


def test_kb_create(tmp_path: Path, monkeypatch: object) -> None:
    import os

    reg_path = tmp_path / "registry.yaml"
    os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

    kb_dir = tmp_path / "my-kb"
    result = runner.invoke(app, ["kb", "create", "my-kb", "--path", str(kb_dir)])
    assert result.exit_code == 0, result.output
    assert "Created" in result.output
    assert kb_dir.exists()
    assert (kb_dir / ".schema.md").exists()

    os.environ.pop("LLMWIKI_REGISTRY_PATH", None)


def test_kb_list_empty(tmp_path: Path) -> None:
    import os

    reg_path = tmp_path / "registry.yaml"
    os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

    result = runner.invoke(app, ["kb", "list"])
    assert result.exit_code == 0
    assert "No knowledge bases" in result.output

    os.environ.pop("LLMWIKI_REGISTRY_PATH", None)


def test_kb_list_with_entries(tmp_path: Path) -> None:
    import os

    reg_path = tmp_path / "registry.yaml"
    os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

    kb_dir = tmp_path / "listed-kb"
    runner.invoke(app, ["kb", "create", "listed-kb", "--path", str(kb_dir)])
    result = runner.invoke(app, ["kb", "list"])
    assert result.exit_code == 0
    assert "listed-kb" in result.output

    os.environ.pop("LLMWIKI_REGISTRY_PATH", None)


def test_kb_delete(tmp_path: Path) -> None:
    import os

    reg_path = tmp_path / "registry.yaml"
    os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

    kb_dir = tmp_path / "del-kb"
    runner.invoke(app, ["kb", "create", "del-kb", "--path", str(kb_dir)])
    result = runner.invoke(app, ["kb", "delete", "del-kb"])
    assert result.exit_code == 0
    assert "Removed" in result.output

    # Files still exist
    assert kb_dir.exists()

    # But registry is empty
    result = runner.invoke(app, ["kb", "list"])
    assert "No knowledge bases" in result.output

    os.environ.pop("LLMWIKI_REGISTRY_PATH", None)


def test_kb_delete_missing(tmp_path: Path) -> None:
    import os

    reg_path = tmp_path / "registry.yaml"
    os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

    result = runner.invoke(app, ["kb", "delete", "ghost"])
    assert result.exit_code == 1

    os.environ.pop("LLMWIKI_REGISTRY_PATH", None)


def test_kb_link(tmp_path: Path) -> None:
    import os

    reg_path = tmp_path / "registry.yaml"
    os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

    kb_dir = tmp_path / "link-kb"
    ws_dir = tmp_path / "workspace"
    ws_dir.mkdir()
    runner.invoke(app, ["kb", "create", "link-kb", "--path", str(kb_dir)])
    result = runner.invoke(app, ["kb", "link", "--workspace", str(ws_dir), "--kb", "link-kb"])
    assert result.exit_code == 0, result.output
    assert "Linked" in result.output

    os.environ.pop("LLMWIKI_REGISTRY_PATH", None)


def test_kb_info(tmp_path: Path) -> None:
    import os

    reg_path = tmp_path / "registry.yaml"
    os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

    kb_dir = tmp_path / "info-kb"
    runner.invoke(app, ["kb", "create", "info-kb", "--path", str(kb_dir), "--desc", "Info test"])
    result = runner.invoke(app, ["kb", "info", "--kb", "info-kb"])
    assert result.exit_code == 0, result.output
    assert "info-kb" in result.output
    assert "Info test" in result.output

    os.environ.pop("LLMWIKI_REGISTRY_PATH", None)


def test_kb_info_no_match(tmp_path: Path) -> None:
    import os

    reg_path = tmp_path / "registry.yaml"
    os.environ["LLMWIKI_REGISTRY_PATH"] = str(reg_path)

    result = runner.invoke(app, ["kb", "info"])
    assert result.exit_code == 1

    os.environ.pop("LLMWIKI_REGISTRY_PATH", None)
