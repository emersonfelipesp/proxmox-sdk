"""DELETE command implementation."""

from __future__ import annotations

import logging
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
def delete(
    path: Annotated[str, typer.Argument(help="API path to delete")],
    force: Annotated[
        bool, typer.Option("--force", "-f", help="Force deletion without confirmation")
    ] = False,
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
    """Delete resources from the Proxmox API.

    Sends a DELETE request to remove a resource. By default, prompts for
    confirmation unless --force is used.

    Examples:
        # Delete with confirmation prompt
        proxmox delete /nodes/pve/qemu/100

        # Delete without confirmation (useful in scripts/automation)
        proxmox delete /nodes/pve/qemu/100 --force

        # Delete with JSON output
        proxmox delete /nodes/pve/qemu/100 --force --json

        # Delete storage resource
        proxmox delete /storage/backup-nfs --force

        # Silently delete in automation (exit code indicates success)
        proxmox delete /nodes/pve/qemu/100 --force 2>/dev/null
    """
    if not force:
        confirm = typer.confirm(f"Delete {path}?")
        if not confirm:
            typer.echo("Cancelled")
            raise typer.Exit()

    ctx_obj = get_context_options()
    path = validate_api_path(path)

    config_mgr, bridge = prepare_command(ctx_obj)
    result = bridge.delete(path)

    formatter = create_formatter(
        config_mgr,
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
        ctx_obj=ctx_obj,
    )

    payload = {
        "status": "success",
        "action": "delete",
        "path": path,
        "data": result,
    }
    formatter.print_output(payload)
    bridge.close()
