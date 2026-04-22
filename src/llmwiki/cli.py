"""LLMWiki CLI entry point."""

from __future__ import annotations

import json
from dataclasses import asdict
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

session_app = typer.Typer(help="Manage sessions.")
app.add_typer(session_app, name="session")

console = Console()

# ── JSON output helper ──────────────────────────────────────

_FMT = Annotated[str, typer.Option("--format", "-f", help="Output format: text or json")]


def _json_print(data: object) -> None:
    """Print data as JSON, converting Path objects to strings."""

    def _default(obj: object) -> object:
        if isinstance(obj, Path):
            return str(obj)
        msg = f"Object of type {type(obj).__name__} is not JSON serializable"
        raise TypeError(msg)

    click.echo(json.dumps(data, indent=2, default=_default))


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
def kb_list(
    fmt: _FMT = "text",
) -> None:
    """List all registered knowledge bases."""
    registry = _get_registry()
    entries = registry.list_entries()

    if fmt == "json":
        _json_print([e.to_dict() for e in entries])
        return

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
    fmt: _FMT = "text",
) -> None:
    """Show details of the current or specified knowledge base."""
    registry = _get_registry()

    entry = registry.resolve(kb_name=kb, workspace=str(Path.cwd()))
    if entry is None:
        console.print("[red]No knowledge base found for this workspace. Use --kb=name.[/red]")
        raise typer.Exit(code=1)

    issues = validate_kb(Path(entry.path))

    if fmt == "json":
        data = entry.to_dict()
        data["issues"] = issues
        data["valid"] = len(issues) == 0
        _json_print(data)
        return

    console.print(f"[bold cyan]{entry.name}[/bold cyan]")
    console.print(f"  Path:        {entry.path}")
    console.print(f"  Description: {entry.description or '[dim]—[/dim]'}")
    console.print(f"  Tags:        {', '.join(entry.tags) or '[dim]—[/dim]'}")
    console.print(f"  Workspaces:  {', '.join(entry.workspaces) or '[dim]—[/dim]'}")
    console.print(f"  Related KBs: {', '.join(entry.related_kbs) or '[dim]—[/dim]'}")

    issues = validate_kb(Path(entry.path))
    if issues:
        console.print(f"\n  [yellow]Issues ({len(issues)}):[/yellow]")
        for issue in issues:
            console.print(f"    • {issue}")
    else:
        console.print("  [green]Structure: valid[/green]")


@kb_app.command("relate")
def kb_relate(
    kb_a: Annotated[str, typer.Argument(help="First KB name")],
    kb_b: Annotated[str, typer.Argument(help="Second KB name")],
) -> None:
    """Create a bidirectional relationship between two knowledge bases."""
    registry = _get_registry()
    entry_a = registry.get(kb_a)
    entry_b = registry.get(kb_b)

    if entry_a is None:
        console.print(f"[red]Knowledge base '{kb_a}' not found.[/red]")
        raise typer.Exit(code=1)
    if entry_b is None:
        console.print(f"[red]Knowledge base '{kb_b}' not found.[/red]")
        raise typer.Exit(code=1)
    if kb_a == kb_b:
        console.print("[red]Cannot relate a KB to itself.[/red]")
        raise typer.Exit(code=1)

    changed = False
    if kb_b not in entry_a.related_kbs:
        entry_a.related_kbs.append(kb_b)
        registry.update(entry_a)
        changed = True
    if kb_a not in entry_b.related_kbs:
        entry_b.related_kbs.append(kb_a)
        registry.update(entry_b)
        changed = True

    if changed:
        console.print(f"[green]Related '{kb_a}' ↔ '{kb_b}'[/green]")
    else:
        console.print(f"[dim]'{kb_a}' and '{kb_b}' are already related.[/dim]")


@kb_app.command("unrelate")
def kb_unrelate(
    kb_a: Annotated[str, typer.Argument(help="First KB name")],
    kb_b: Annotated[str, typer.Argument(help="Second KB name")],
) -> None:
    """Remove the relationship between two knowledge bases."""
    registry = _get_registry()
    entry_a = registry.get(kb_a)
    entry_b = registry.get(kb_b)

    if entry_a is None:
        console.print(f"[red]Knowledge base '{kb_a}' not found.[/red]")
        raise typer.Exit(code=1)
    if entry_b is None:
        console.print(f"[red]Knowledge base '{kb_b}' not found.[/red]")
        raise typer.Exit(code=1)

    changed = False
    if kb_b in entry_a.related_kbs:
        entry_a.related_kbs.remove(kb_b)
        registry.update(entry_a)
        changed = True
    if kb_a in entry_b.related_kbs:
        entry_b.related_kbs.remove(kb_a)
        registry.update(entry_b)
        changed = True

    if changed:
        console.print(f"[yellow]Unrelated '{kb_a}' ↔ '{kb_b}'[/yellow]")
    else:
        console.print(f"[dim]'{kb_a}' and '{kb_b}' were not related.[/dim]")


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
    page: Annotated[str, typer.Argument(help="Wiki page path relative to KB (e.g. wiki/concepts/caching.md)")],
    content: Annotated[str | None, typer.Option("--content", "-c", help="Page body content")] = None,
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
    fmt: _FMT = "text",
) -> None:
    """Read a wiki page."""
    kb_path = _resolve_kb_path(kb)
    page_path = kb_path / page

    try:
        post = read_page(page_path)
    except FileNotFoundError:
        console.print(f"[red]Page not found: {page}[/red]")
        raise typer.Exit(code=1) from None

    if fmt == "json":
        _json_print({"metadata": dict(post.metadata), "content": post.content})
        return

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
    fmt: _FMT = "text",
) -> None:
    """Ingest a source document into the knowledge base."""
    kb_path = _resolve_kb_path(kb)

    if not source.exists():
        console.print(f"[red]Source file not found: {source}[/red]")
        raise typer.Exit(code=1)
    result = ingest_source(source, kb_path, copy_to_raw=not no_copy)

    if fmt == "json":
        _json_print(
            {
                "source_page": str(result.source_page.relative_to(kb_path)),
                "created_pages": [str(p.relative_to(kb_path)) for p in result.created_pages],
                "updated_pages": [str(p.relative_to(kb_path)) for p in result.updated_pages],
                "skipped": result.skipped,
                "contradictions": [
                    {
                        "page": str(c.page_path.name),
                        "field": c.field,
                        "existing": c.existing_value,
                        "new": c.new_value,
                    }
                    for c in result.contradictions
                ],
            }
        )
        return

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
            console.print(f"    • {c.page_path.name}: {c.field} ({c.existing_value} ≠ {c.new_value})")


@app.command("search")
def cmd_search(
    query: Annotated[str, typer.Argument(help="Search query")],
    kb: Annotated[str | None, typer.Option("--kb", help="KB name, or 'all' for federated search")] = None,
    top: Annotated[int, typer.Option("--top", "-n", help="Number of results")] = 10,
    mode: Annotated[
        str,
        typer.Option("--mode", "-m", help="Search mode: hybrid, bm25, or vector"),
    ] = "hybrid",
    fmt: _FMT = "text",
    include_private: Annotated[bool, typer.Option("--include-private", help="Include private-scoped pages in federated search")] = False,
) -> None:
    """Search the knowledge base."""
    from llmwiki.search import bm25_search, federated_search, hybrid_search, vector_search

    # Federated search across all (or related) KBs
    if kb == "all":
        registry = _get_registry()
        results = federated_search(query, registry, top_n=top, mode=mode, include_private=include_private)

        if fmt == "json":
            _json_print([asdict(r) for r in results])
            return

        if not results:
            console.print("[dim]No results found.[/dim]")
            return

        table = Table(title=f"Federated Search: {query}")
        table.add_column("#", style="dim", width=3)
        table.add_column("KB", style="magenta")
        table.add_column("Title", style="cyan")
        table.add_column("Type")
        table.add_column("Score", justify="right")
        table.add_column("Conf", justify="right")
        table.add_column("Path", style="dim")

        for i, r in enumerate(results, 1):
            table.add_row(
                str(i),
                r.kb_name,
                r.page_title,
                r.page_type,
                f"{r.score:.3f}",
                f"{r.confidence:.1f}",
                r.page_path,
            )

        console.print(table)

        if results:
            console.print(f"\n[bold]Top result snippet:[/bold]\n{results[0].snippet}")
        return

    kb_path = _resolve_kb_path(kb)

    if mode == "bm25":
        results = bm25_search(query, kb_path, top_n=top)
    elif mode == "vector":
        results = vector_search(query, kb_path, top_n=top)
    else:
        results = hybrid_search(query, kb_path, top_n=top)

    if fmt == "json":
        _json_print([asdict(r) for r in results])
        return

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


@app.command("backlinks")
def cmd_backlinks(
    page: Annotated[str, typer.Argument(help="Page path relative to KB (e.g. wiki/concepts/caching.md)")],
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    fmt: _FMT = "text",
) -> None:
    """Show all pages that link to the given page."""
    from llmwiki.graph import build_graph

    kb_path = _resolve_kb_path(kb)
    graph = build_graph(kb_path)
    incoming = graph.incoming(page)

    if fmt == "json":
        _json_print(
            [
                {
                    "source": e.source,
                    "type": e.rel_type,
                    "confidence": e.confidence,
                }
                for e in incoming
            ]
        )
        return

    if not incoming:
        console.print(f"[dim]No backlinks found for {page}[/dim]")
        return

    table = Table(title=f"Backlinks → {page}")
    table.add_column("Source", style="cyan")
    table.add_column("Type")
    table.add_column("Confidence", justify="right")

    for e in incoming:
        table.add_row(e.source, e.rel_type, f"{e.confidence:.2f}")

    console.print(table)


@app.command("graph")
def cmd_graph(
    page: Annotated[str, typer.Argument(help="Starting page path relative to KB")],
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    depth: Annotated[int, typer.Option("--depth", "-d", help="Max traversal depth")] = 2,
    rel_type: Annotated[str | None, typer.Option("--type", "-t", help="Filter by relationship type")] = None,
    fmt: _FMT = "text",
) -> None:
    """Explore the knowledge graph from a starting page."""
    from llmwiki.graph import build_graph

    kb_path = _resolve_kb_path(kb)
    graph = build_graph(kb_path)
    reachable = graph.walk([page], max_depth=depth, rel_type=rel_type)

    if fmt == "json":
        outgoing = graph.outgoing(page)
        incoming = graph.incoming(page)
        _json_print(
            {
                "page": page,
                "reachable": reachable,
                "outgoing": [{"target": e.target, "type": e.rel_type, "confidence": e.confidence} for e in outgoing],
                "incoming": [{"source": e.source, "type": e.rel_type, "confidence": e.confidence} for e in incoming],
            }
        )
        return

    if not reachable:
        console.print(f"[dim]No connected pages found from {page}[/dim]")
        return

    console.print(f"[bold]Graph from {page} (depth={depth}):[/bold]\n")
    for p in reachable:
        marker = " [bold cyan]←[/bold cyan]" if p == page else ""
        console.print(f"  • {p}{marker}")


@app.command("lint")
def cmd_lint(
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    fix: Annotated[bool, typer.Option("--fix", help="Auto-fix safe issues")] = False,
    fmt: _FMT = "text",
) -> None:
    """Run health checks on the knowledge base."""
    from llmwiki.lint import lint_kb

    kb_path = _resolve_kb_path(kb)
    report = lint_kb(kb_path, fix=fix)

    if fmt == "json":
        _json_print(
            {
                "pages_checked": report.pages_checked,
                "errors": report.error_count,
                "warnings": report.warning_count,
                "fixes_applied": report.fixes_applied,
                "issues": [
                    {
                        "page": i.page,
                        "rule": i.rule,
                        "severity": i.severity,
                        "message": i.message,
                        "fixable": i.fixable,
                    }
                    for i in report.issues
                ],
            }
        )
        return

    if not report.issues:
        console.print(f"[green]✓ {report.pages_checked} pages checked — no issues found[/green]")
        return

    table = Table(title=f"Lint: {report.pages_checked} pages, {report.error_count} errors, {report.warning_count} warnings")
    table.add_column("Severity", width=8)
    table.add_column("Rule", style="cyan")
    table.add_column("Page", style="dim")
    table.add_column("Message")

    for issue in report.issues:
        sev_style = "red bold" if issue.severity == "error" else "yellow"
        table.add_row(
            f"[{sev_style}]{issue.severity}[/{sev_style}]",
            issue.rule,
            issue.page,
            issue.message,
        )

    console.print(table)

    if report.fixes_applied:
        console.print(f"\n[green]✓ {report.fixes_applied} fix(es) applied[/green]")
    elif report.fixable_count and not fix:
        console.print(f"\n[dim]{report.fixable_count} issue(s) are auto-fixable. Run with --fix to apply.[/dim]")


@app.command("duplicates")
def cmd_duplicates(
    fmt: _FMT = "text",
) -> None:
    """Detect duplicate entities across knowledge bases."""
    from llmwiki.federation import detect_duplicates

    registry = _get_registry()
    dups = detect_duplicates(registry)

    if fmt == "json":
        _json_print(
            [
                {
                    "name": d.name,
                    "occurrences": [
                        {
                            "kb": o.kb_name,
                            "page_path": o.page_path,
                            "title": o.title,
                            "type": o.page_type,
                            "confidence": o.confidence,
                        }
                        for o in d.occurrences
                    ],
                }
                for d in dups
            ]
        )
        return

    if not dups:
        console.print("[green]No duplicate entities found across KBs.[/green]")
        return

    table = Table(title="Cross-KB Duplicate Entities")
    table.add_column("Entity", style="cyan")
    table.add_column("KB", style="magenta")
    table.add_column("Page Path", style="dim")
    table.add_column("Confidence", justify="right")

    for d in dups:
        for i, o in enumerate(d.occurrences):
            table.add_row(
                d.name if i == 0 else "",
                o.kb_name,
                o.page_path,
                f"{o.confidence:.2f}",
            )

    console.print(table)


@app.command("cross-contradictions")
def cmd_cross_contradictions(
    fmt: _FMT = "text",
) -> None:
    """Detect contradictions across knowledge bases."""
    from llmwiki.federation import detect_cross_kb_contradictions

    registry = _get_registry()
    contradictions = detect_cross_kb_contradictions(registry)

    if fmt == "json":
        _json_print(
            [
                {
                    "entity": c.entity,
                    "field": c.field,
                    "kb_a": c.kb_a,
                    "value_a": c.value_a,
                    "kb_b": c.kb_b,
                    "value_b": c.value_b,
                }
                for c in contradictions
            ]
        )
        return

    if not contradictions:
        console.print("[green]No cross-KB contradictions found.[/green]")
        return

    table = Table(title="Cross-KB Contradictions")
    table.add_column("Entity", style="cyan")
    table.add_column("Field")
    table.add_column("KB A", style="magenta")
    table.add_column("Value A")
    table.add_column("KB B", style="magenta")
    table.add_column("Value B")

    for c in contradictions:
        table.add_row(c.entity, c.field, c.kb_a, c.value_a, c.kb_b, c.value_b)

    console.print(table)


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


# ── Session subcommands ─────────────────────────────────────


@session_app.command("start")
def session_start(
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    fmt: _FMT = "text",
) -> None:
    """Start a new session (or resume existing)."""
    from llmwiki.session import start_session

    kb_path = _resolve_kb_path(kb)
    info = start_session(kb_path)
    append_log(kb_path, f"session start: {info.title}")

    if fmt == "json":
        _json_print(asdict(info))
        return

    if info.status == "active":
        console.print(f"[green]Session active: {info.title}[/green]")
    else:
        console.print(f"[green]Resumed session: {info.title}[/green]")
    console.print(f"  Path: {info.path}")


@session_app.command("end")
def session_end(
    summary: Annotated[str, typer.Option("--summary", "-s", help="Session summary")] = "",
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    fmt: _FMT = "text",
) -> None:
    """End the active session, archive it, and consolidate observations."""
    from llmwiki.session import consolidate_session, end_session

    kb_path = _resolve_kb_path(kb)

    try:
        info = end_session(kb_path, summary=summary)
    except FileNotFoundError:
        console.print("[red]No active session to end.[/red]")
        raise typer.Exit(code=1) from None

    append_log(kb_path, f"session end: {info.title}")

    # Consolidate observations into a wiki page
    page = consolidate_session(kb_path, info)
    if page:
        append_log(kb_path, f"session consolidate: {page.relative_to(kb_path)}")

    if fmt == "json":
        data = asdict(info)
        data["consolidated"] = str(page.relative_to(kb_path)) if page else None
        _json_print(data)
        return

    console.print(f"[green]Session archived: {info.title}[/green]")
    console.print(f"  Archive: {info.path}")
    if page:
        console.print(f"  Consolidated to: {page.relative_to(kb_path)}")
    elif not info.observations:
        console.print("  [dim]No observations to consolidate.[/dim]")


@session_app.command("latest")
def session_latest(
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    fmt: _FMT = "text",
) -> None:
    """Show the current active session."""
    from llmwiki.session import get_latest

    kb_path = _resolve_kb_path(kb)
    info = get_latest(kb_path)

    if fmt == "json":
        _json_print(asdict(info) if info else None)
        return

    if info is None:
        console.print("[dim]No active session. Use 'llmwiki session start'.[/dim]")
        return

    console.print(f"[bold cyan]{info.title}[/bold cyan]")
    console.print(f"  Status:  {info.status}")
    console.print(f"  Started: {info.started}")
    console.print(f"  Path:    {info.path}")
    if info.observations:
        console.print(f"  Observations: {len(info.observations)}")
        for obs in info.observations[-5:]:
            console.print(f"    • {obs}")


@session_app.command("observe")
def session_observe(
    observation: Annotated[str, typer.Argument(help="Observation to record")],
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    fmt: _FMT = "text",
) -> None:
    """Add an observation to the active session."""
    from llmwiki.session import add_observation

    kb_path = _resolve_kb_path(kb)

    try:
        info = add_observation(kb_path, observation)
    except FileNotFoundError:
        console.print("[red]No active session. Use 'llmwiki session start' first.[/red]")
        raise typer.Exit(code=1) from None

    if fmt == "json":
        _json_print({"observation_count": len(info.observations)})
        return

    console.print(f"[green]Recorded observation ({len(info.observations)} total)[/green]")


@session_app.command("checkpoint")
def session_checkpoint(
    note: Annotated[str, typer.Option("--note", "-n", help="Checkpoint note")] = "",
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    fmt: _FMT = "text",
) -> None:
    """Save a mid-conversation checkpoint without ending the session."""
    from llmwiki.session import checkpoint_session

    kb_path = _resolve_kb_path(kb)

    try:
        info = checkpoint_session(kb_path, note=note)
    except FileNotFoundError:
        console.print("[red]No active session. Use 'llmwiki session start' first.[/red]")
        raise typer.Exit(code=1) from None

    append_log(kb_path, f"session checkpoint: {info.title}")

    if fmt == "json":
        _json_print({"status": "checkpointed", "observations": len(info.observations)})
        return

    console.print(f"[green]Checkpoint saved ({len(info.observations)} observations)[/green]")


@app.command("supersede")
def cmd_supersede(
    page: Annotated[str, typer.Argument(help="Wiki page path relative to KB")],
    content: Annotated[str, typer.Option("--content", "-c", help="New page content")],
    reason: Annotated[str, typer.Option("--reason", "-r", help="Why this supersedes the old version")] = "",
    confidence: Annotated[float | None, typer.Option("--confidence", help="New confidence")] = None,
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    fmt: _FMT = "text",
) -> None:
    """Update a wiki page while preserving its history."""
    from llmwiki.wiki import supersede_page

    kb_path = _resolve_kb_path(kb)
    page_path = kb_path / page

    if not page_path.exists():
        console.print(f"[red]Page not found: {page}[/red]")
        raise typer.Exit(code=1)

    new_meta: dict[str, object] = {}
    if confidence is not None:
        new_meta["confidence"] = confidence

    supersede_page(page_path, content, new_metadata=new_meta or None, reason=reason)
    append_log(kb_path, f"supersede {page}: {reason or 'updated'}")
    rebuild_index(kb_path)

    if fmt == "json":
        _json_print({"status": "superseded", "page": page, "reason": reason})
        return

    console.print(f"[green]Superseded {page}[/green]")
    if reason:
        console.print(f"  Reason: {reason}")


@session_app.command("list")
def session_list(
    kb: Annotated[str | None, typer.Option("--kb", help="KB name")] = None,
    fmt: _FMT = "text",
) -> None:
    """List archived sessions."""
    from llmwiki.session import list_archived

    kb_path = _resolve_kb_path(kb)
    sessions = list_archived(kb_path)

    if fmt == "json":
        _json_print([asdict(s) for s in sessions])
        return

    if not sessions:
        console.print("[dim]No archived sessions.[/dim]")
        return

    table = Table(title="Archived Sessions")
    table.add_column("Title", style="cyan")
    table.add_column("Started")
    table.add_column("Observations", justify="right")
    table.add_column("Summary")

    for s in sessions:
        table.add_row(
            s.title,
            s.started,
            str(len(s.observations)),
            s.summary[:60] + "…" if len(s.summary) > 60 else s.summary,
        )

    console.print(table)


@app.callback()
def main() -> None:
    """LLMWiki — build and maintain knowledge bases with LLM agents."""


if __name__ == "__main__":
    app()
