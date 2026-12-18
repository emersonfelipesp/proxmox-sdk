"""USAGE command implementation."""

from __future__ import annotations

import logging
from typing import Annotated, Optional

import typer

from ..app import app
from ..output import OutputFormatter, get_context_options, resolve_output_format

logger = logging.getLogger(__name__)


@app.command()
def usage(
    path: Annotated[str, typer.Argument(help="API path to get usage for")],
    command: Annotated[
        Optional[str],
        typer.Option("--command", help="HTTP method to inspect (GET, POST, PUT, DELETE)"),
    ] = None,
    returns: Annotated[bool, typer.Option("--returns", help="Include return schema")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Verbose output")] = False,
    output: Annotated[
        Optional[str],
        typer.Option(
            "--output", "-o", help="Output format (human, json, yaml, markdown, table, text, raw)"
        ),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json", help="Shortcut for --output json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml", help="Shortcut for --output yaml")] = False,
    markdown_output: Annotated[
        bool, typer.Option("--markdown", help="Shortcut for --output markdown")
    ] = False,
) -> None:
    """Show API schema and usage information for an endpoint.

    Examples:
        proxmox usage /nodes/pve1/qemu/100
        proxmox usage /nodes/pve1/qemu/100 --command GET
        proxmox usage /nodes/pve1/qemu/100 --command POST --returns
    """
    ctx_obj = get_context_options()
    output_fmt = resolve_output_format(
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
        fallback=ctx_obj.get("output_format", "human"),
    )
    formatter = OutputFormatter(format=output_fmt, colors=True)

    payload: dict[str, object] = {
        "path": path,
        "method": command or "GET",
        "returns_requested": returns,
        "verbose": verbose,
    }

    if returns:
        payload["returns"] = "Included in verbose output"
    if verbose:
        payload["details"] = "Detailed schema information would be displayed here"

    formatter.print_output(payload)
