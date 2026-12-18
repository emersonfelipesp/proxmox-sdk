"""Docs command group for generating CLI capture documentation."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from .app import app

docs_app = typer.Typer(
    no_args_is_help=True,
    help="Generate CLI documentation artifacts for MkDocs.",
)


@docs_app.command("generate-capture")
def docs_generate_capture(
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Markdown output path (default: <repo>/docs/generated/proxmox-command-capture.md).",
        ),
    ] = None,
    raw_dir: Annotated[
        Path | None,
        typer.Option(
            "--raw-dir", help="JSON artifact directory (default: <repo>/docs/generated/raw)."
        ),
    ] = None,
    max_lines: Annotated[
        int,
        typer.Option("--max-lines", help="Max lines per output block in the generated Markdown."),
    ] = 200,
    max_chars: Annotated[
        int,
        typer.Option(
            "--max-chars", help="Max characters per output block in the generated Markdown."
        ),
    ] = 120_000,
) -> None:
    """Capture proxmox CLI command input/output recursively from the command tree."""
    try:
        from .docgen_capture import generate_command_capture_docs, resolve_capture_paths

        out, raw = resolve_capture_paths(output, raw_dir)
    except FileNotFoundError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc

    code = generate_command_capture_docs(
        output=out,
        raw_dir=raw,
        max_lines=max_lines,
        max_chars=max_chars,
    )
    raise typer.Exit(code=code)


app.add_typer(docs_app, name="docs")
