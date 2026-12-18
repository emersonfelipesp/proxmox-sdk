"""LS command implementation."""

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


def _apply_filter(result: list[dict], filter_expr: str) -> list[dict]:
    """Apply client-side filter to results.

    Filter format: "field=value" or "field~contains" for substring match
    """
    if not filter_expr or not result:
        return result

    try:
        if "~" in filter_expr:
            field, pattern = filter_expr.split("~", 1)
            return [
                r for r in result if field in r and pattern.lower() in str(r.get(field, "")).lower()
            ]
        elif "=" in filter_expr:
            field, value = filter_expr.split("=", 1)
            return [r for r in result if r.get(field) == value]
        else:
            return result
    except ValueError, KeyError:
        return result


@app.command()
@cli_error_handler
def ls(
    path: Annotated[str, typer.Argument(help="API path to list")],
    columns: Annotated[
        Optional[str], typer.Option("--columns", "-c", help="Comma-separated columns to display")
    ] = None,
    sort: Annotated[Optional[str], typer.Option("--sort", help="Field to sort by")] = None,
    reverse: Annotated[bool, typer.Option("--reverse", "-r", help="Sort in reverse order")] = False,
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
    """List child resources at a given API path.

    Fetches a collection from the API endpoint and displays the results
    with optional sorting, filtering, pagination, and format selection.

    Filtering syntax:
        - field=value      : Exact match
        - field~substring  : Case-insensitive substring match

    Examples:
        # List all nodes
        proxmox ls /nodes

        # List VMs on a node
        proxmox ls /nodes/pve1/qemu

        # List with specific columns
        proxmox ls /nodes/pve1/qemu --columns vmid,name,status

        # Sort and limit results
        proxmox ls /nodes/pve1/qemu --sort name --reverse --limit 10

        # Filter running VMs and display as table
        proxmox ls /nodes/pve1/qemu --filter status=running --output table

        # Pagination (skip first 20, get 10)
        proxmox ls /nodes/pve1/qemu --offset 20 --limit 10

        # Watch mode (refresh every 5 seconds)
        proxmox ls /nodes/pve1/qemu --watch 5

        # Get storage list as JSON
        proxmox ls /storage --json
    """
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
        result = bridge.list_children(path)

        if filter:
            result = _apply_filter(result, filter)

        if sort and isinstance(result, list) and result and isinstance(result[0], dict):
            result = sorted(result, key=lambda x: str(x.get(sort, "")), reverse=reverse)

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
