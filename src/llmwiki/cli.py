"""LLMWiki CLI entry point."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import click
import typer
from rich.console import Console
from rich.table import Table

from llmwiki.config import KBEntry, Registry
from llmwiki.ingest import ingest_source
from llmwiki.kb import create_kb_scaffold, validate_kb
from llmwiki.wiki import append_log, read_page, rebuild_index, write_page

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


# ── Page commands ───────────────────────────────────────────


def _resolve_kb_path(kb_name: str | None) -> Path:
    """Resolve KB path from name or workspace, exit on failure."""
    registry = _get_registry()
    entry = registry.resolve(kb_name=kb_name, workspace=str(Path.cwd()))
    if entry is None:
        console.print("[red]No knowledge base found. Use --kb=name.[/red]")
        raise typer.Exit(code=1)
    return Path(entry.path)


@app.command("write")
def cmd_write(
    page: Annotated[
        str, typer.Argument(help="Wiki page path relative to KB (e.g. wiki/concepts/caching.md)")
    ],
    content: Annotated[
        str | None, typer.Option("--content", "-c", help="Page body content")
    ] = None,
    title: Annotated[str | None, typer.Option("--title", help="Page title")] = None,
    page_type: Annotated[str, typer.Option("--type", help="Page type")] = "concept",
    tags: Annotated[str | None, typer.Option("--tags", help="Comma-separated tags")] = None,
    confidence: Annotated[float, typer.Option("--confidence", help="Confidence 0.0-1.0")] = 0.5,
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    stdin: Annotated[bool, typer.Option("--stdin", help="Read content from stdin")] = False,
) -> None:
    """Write or update a wiki page."""
    import sys

    kb_path = _resolve_kb_path(kb)
    page_path = kb_path / page

    # Determine content
    if stdin:
        body = sys.stdin.read()
    elif content is not None:
        body = content
    elif page_path.exists():
        body = read_page(page_path).content
    else:
        body = ""

    # Build metadata
    tag_list = [t.strip() for t in tags.split(",")] if tags else []
    metadata: dict[str, object] = {"type": page_type, "tags": tag_list, "confidence": confidence}
    if title:
        metadata["title"] = title

    write_page(page_path, body, metadata)
    append_log(kb_path, f"write {page}")
    rebuild_index(kb_path)

    # Auto-embed the written page (best-effort)
    try:
        from llmwiki.vectorize import embed_page

        embed_page(page_path, kb_path)
    except Exception:  # noqa: S110 — embedding is best-effort
        pass

    console.print(f"[green]Wrote {page}[/green]")


@app.command("read")
def cmd_read(
    page: Annotated[str, typer.Argument(help="Wiki page path relative to KB")],
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    meta_only: Annotated[bool, typer.Option("--meta", help="Show only frontmatter")] = False,
) -> None:
    """Read a wiki page."""
    kb_path = _resolve_kb_path(kb)
    page_path = kb_path / page

    try:
        post = read_page(page_path)
    except FileNotFoundError:
        console.print(f"[red]Page not found: {page}[/red]")
        raise typer.Exit(code=1) from None

    if meta_only:
        import yaml

        console.print(yaml.dump(dict(post.metadata), default_flow_style=False, sort_keys=False))
    else:
        console.print(post.content)


@app.command("ingest")
def cmd_ingest(
    source: Annotated[Path, typer.Argument(help="Path to source file to ingest")],
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    no_copy: Annotated[bool, typer.Option("--no-copy", help="Don't copy source to raw/")] = False,
) -> None:
    """Ingest a source document into the knowledge base."""
    kb_path = _resolve_kb_path(kb)

    if not source.exists():
        console.print(f"[red]Source file not found: {source}[/red]")
        raise typer.Exit(code=1)
    result = ingest_source(source, kb_path, copy_to_raw=not no_copy)

    console.print(f"[green]Ingested '{source.name}'[/green]")
    console.print(f"  Source page: {result.source_page.relative_to(kb_path)}")
    if result.created_pages:
        console.print(f"  Created {len(result.created_pages)} pages:")
        for p in result.created_pages:
            console.print(f"    • {p.relative_to(kb_path)}")
    if result.skipped:
        console.print(f"  Skipped (existing): {len(result.skipped)}")
    if result.contradictions:
        console.print(f"  [yellow]Contradictions ({len(result.contradictions)}):[/yellow]")
        for c in result.contradictions:
            console.print(
                f"    • {c.page_path.name}: {c.field} ({c.existing_value} ≠ {c.new_value})"
            )


@app.command("search")
def cmd_search(
    query: Annotated[str, typer.Argument(help="Search query")],
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    top: Annotated[int, typer.Option("--top", "-n", help="Number of results")] = 10,
    mode: Annotated[
        str,
        typer.Option("--mode", "-m", help="Search mode: hybrid, bm25, or vector"),
    ] = "hybrid",
) -> None:
    """Search the knowledge base."""
    from llmwiki.search import bm25_search, hybrid_search, vector_search

    kb_path = _resolve_kb_path(kb)

    if mode == "bm25":
        results = bm25_search(query, kb_path, top_n=top)
    elif mode == "vector":
        results = vector_search(query, kb_path, top_n=top)
    else:
        results = hybrid_search(query, kb_path, top_n=top)

    if not results:
        console.print("[dim]No results found.[/dim]")
        return

    table = Table(title=f"Search: {query}")
    table.add_column("#", style="dim", width=3)
    table.add_column("Title", style="cyan")
    table.add_column("Type")
    table.add_column("Score", justify="right")
    table.add_column("Conf", justify="right")
    table.add_column("Path", style="dim")

    for i, r in enumerate(results, 1):
        table.add_row(
            str(i),
            r.page_title,
            r.page_type,
            f"{r.score:.3f}",
            f"{r.confidence:.1f}",
            r.page_path,
        )

    console.print(table)

    if results:
        console.print(f"\n[bold]Top result snippet:[/bold]\n{results[0].snippet}")


@app.command("vectorize")
def cmd_vectorize(
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
) -> None:
    """Rebuild the vector store for a knowledge base."""
    from llmwiki.vectorize import embed_all

    kb_path = _resolve_kb_path(kb)
    total = embed_all(kb_path)
    append_log(kb_path, f"vectorize: {total} chunks embedded")
    console.print(f"[green]Embedded {total} chunks into vector store[/green]")


@app.callback()
def main() -> None:
    """LLMWiki — build and maintain knowledge bases with LLM agents."""


if __name__ == "__main__":
    app()
