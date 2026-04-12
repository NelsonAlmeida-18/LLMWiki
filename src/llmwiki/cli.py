"""LLMWiki CLI entry point."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import click
import typer
from rich.console import Console
from rich.table import Table

from llmwiki.config import KBEntry, Registry
from llmwiki.kb import create_kb_scaffold, validate_kb

app = typer.Typer(
    name="llmwiki",
    help="Persistent, compounding knowledge management for LLM agents.",
    no_args_is_help=True,
)

kb_app = typer.Typer(help="Manage knowledge bases.")
app.add_typer(kb_app, name="kb")

console = Console()

# ── Shared state ────────────────────────────────────────────


def _get_registry() -> Registry:
    """Get the registry, respecting LLMWIKI_REGISTRY_PATH env var for testing."""
    import os

    env_path = os.environ.get("LLMWIKI_REGISTRY_PATH")
    if env_path:
        return Registry(registry_path=Path(env_path))
    return Registry()


# ── KB subcommands ──────────────────────────────────────────


@kb_app.command("create")
def kb_create(
    name: Annotated[str, typer.Argument(help="Name for the knowledge base")],
    path: Annotated[
        Path,
        typer.Option("--path", "-p", help="Directory path for the KB"),
    ],
    desc: Annotated[str, typer.Option("--desc", "-d", help="Description")] = "",
    tags: Annotated[str | None, typer.Option("--tags", "-t", help="Comma-separated tags")] = None,
) -> None:
    """Create a new knowledge base."""
    registry = _get_registry()
    tag_list = [t.strip() for t in tags.split(",")] if tags else []

    # Create the directory scaffold
    resolved = create_kb_scaffold(path, name, desc, tag_list)

    # Register it
    entry = KBEntry(
        name=name,
        path=str(resolved),
        description=desc,
        tags=tag_list,
    )
    registry.add(entry)
    console.print(f"[green]Created knowledge base '{name}' at {resolved}[/green]")


@kb_app.command("list")
def kb_list() -> None:
    """List all registered knowledge bases."""
    registry = _get_registry()
    entries = registry.list_entries()

    if not entries:
        console.print("[dim]No knowledge bases registered.[/dim]")
        return

    table = Table(title="Knowledge Bases")
    table.add_column("Name", style="cyan")
    table.add_column("Path")
    table.add_column("Description")
    table.add_column("Tags")
    table.add_column("Workspaces")

    for e in entries:
        table.add_row(
            e.name,
            e.path,
            e.description,
            ", ".join(e.tags),
            ", ".join(e.workspaces),
        )

    console.print(table)


@kb_app.command("delete")
def kb_delete(
    name: Annotated[str, typer.Argument(help="Name of the KB to remove from registry")],
) -> None:
    """Remove a knowledge base from the registry (does not delete files)."""
    registry = _get_registry()
    try:
        registry.remove(name)
    except KeyError:
        console.print(f"[red]Knowledge base '{name}' not found.[/red]")
        raise typer.Exit(code=1) from None
    console.print(f"[yellow]Removed '{name}' from registry. Files were not deleted.[/yellow]")


@kb_app.command("link")
def kb_link(
    workspace: Annotated[
        Path,
        typer.Option("--workspace", "-w", help="Workspace path to link"),
    ] = Path(),
    kb: Annotated[str | None, typer.Option("--kb", help="KB name (or auto-detect)")] = None,
) -> None:
    """Link a workspace directory to a knowledge base."""
    registry = _get_registry()
    resolved_ws = str(workspace.resolve())

    # Determine which KB to link to
    if kb:
        entry = registry.get(kb)
    else:
        entries = registry.list_entries()
        if not entries:
            console.print("[red]No knowledge bases registered. Create one first.[/red]")
            raise typer.Exit(code=1)
        if len(entries) == 1:
            entry = entries[0]
        else:
            # Interactive selection
            names = [e.name for e in entries]
            choice = typer.prompt(
                "Select a knowledge base",
                type=click.Choice(names),
            )
            entry = registry.get(choice)

    if entry is None:
        console.print(f"[red]Knowledge base '{kb}' not found.[/red]")
        raise typer.Exit(code=1)

    if resolved_ws not in entry.workspaces:
        entry.workspaces.append(resolved_ws)
        registry.update(entry)

    console.print(f"[green]Linked '{resolved_ws}' → '{entry.name}'[/green]")


@kb_app.command("info")
def kb_info(
    kb: Annotated[str | None, typer.Option("--kb", help="KB name (or auto-detect)")] = None,
) -> None:
    """Show details of the current or specified knowledge base."""
    registry = _get_registry()

    entry = registry.resolve(kb_name=kb, workspace=str(Path.cwd()))
    if entry is None:
        console.print("[red]No knowledge base found for this workspace. Use --kb=name.[/red]")
        raise typer.Exit(code=1)

    console.print(f"[bold cyan]{entry.name}[/bold cyan]")
    console.print(f"  Path:        {entry.path}")
    console.print(f"  Description: {entry.description or '[dim]—[/dim]'}")
    console.print(f"  Tags:        {', '.join(entry.tags) or '[dim]—[/dim]'}")
    console.print(f"  Workspaces:  {', '.join(entry.workspaces) or '[dim]—[/dim]'}")

    issues = validate_kb(Path(entry.path))
    if issues:
        console.print(f"\n  [yellow]Issues ({len(issues)}):[/yellow]")
        for issue in issues:
            console.print(f"    • {issue}")
    else:
        console.print("  [green]Structure: valid[/green]")


@app.callback()
def main() -> None:
    """LLMWiki — build and maintain knowledge bases with LLM agents."""


if __name__ == "__main__":
    app()
