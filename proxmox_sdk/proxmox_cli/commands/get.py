"""GET command implementation."""

from __future__ import annotations

import logging
import time
from typing import Annotated, Optional

import typer

from ..app import app
from ..decorators import cli_error_handler
from ..output import get_context_options
from ..utils import validate_api_path
from ._common import create_formatter, prepare_command

logger = logging.getLogger(__name__)


@app.command()
@cli_error_handler
def get(
    path: Annotated[str, typer.Argument(help="API path to retrieve")],
    columns: Annotated[
        Optional[str], typer.Option("--columns", "-c", help="Comma-separated columns to display")
    ] = None,
    limit: Annotated[
        Optional[int], typer.Option("--limit", "-l", help="Maximum number of results to return")
    ] = None,
    offset: Annotated[
        Optional[int], typer.Option("--offset", help="Number of results to skip (for pagination)")
    ] = None,
    filter: Annotated[
        Optional[str],
        typer.Option("--filter", "-f", help="Filter results (field=value or field~substring)"),
    ] = None,
    watch: Annotated[
        Optional[int],
        typer.Option("--watch", "-w", help="Refresh every N seconds (Ctrl+C to stop)"),
    ] = None,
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
    """Retrieve resources from the Proxmox API.

    Fetches data from API endpoints with optional filtering, pagination,
    watching/monitoring, and flexible output formatting.

    Examples:
        # List all nodes
        proxmox get /nodes

        # Get specific node info
        proxmox get /nodes/pve1/status

        # Get VMs on a node
        proxmox get /nodes/pve1/qemu --output json

        # Filter results
        proxmox get /nodes/pve1/qemu --filter status=running --limit 10

        # Watch resource for changes (refresh every 5 seconds)
        proxmox get /nodes/pve1/status --watch 5

        # Get storage list with YAML output
        proxmox get /storage --yaml

        # Select specific columns
        proxmox get /nodes/pve1/qemu --columns vmid,name,status --output table
    """
    from .ls import _apply_filter

    ctx_obj = get_context_options()
    path = validate_api_path(path)

    config_mgr, bridge = prepare_command(ctx_obj)
    formatter = create_formatter(
        config_mgr,
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
        ctx_obj=ctx_obj,
    )

    cols = columns.split(",") if columns else None

    def execute_and_print():
        result = bridge.get(path)

        if filter and isinstance(result, list):
            result = _apply_filter(result, filter)

        if isinstance(result, list):
            if offset:
                result = result[offset:]
            if limit:
                result = result[:limit]

        formatter.print_output(result, columns=cols)

    if watch:
        try:
            while True:
                execute_and_print()
                typer.echo(f"\n--- Refreshed every {watch}s (Ctrl+C to stop) ---", err=True)
                time.sleep(watch)
        except KeyboardInterrupt:
            typer.echo("\nWatch mode stopped.", err=True)
    else:
        execute_and_print()

    bridge.close()
