"""LLMWiki CLI entry point."""

import typer

app = typer.Typer(
    name="llmwiki",
    help="Persistent, compounding knowledge management for LLM agents.",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    """LLMWiki — build and maintain knowledge bases with LLM agents."""


if __name__ == "__main__":
    app()
