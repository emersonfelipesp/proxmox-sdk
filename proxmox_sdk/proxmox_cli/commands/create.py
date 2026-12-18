"""CREATE command implementation."""

from __future__ import annotations

import logging
from typing import Annotated, Optional

import typer

from ..app import app
from ..decorators import cli_error_handler
from ..output import get_context_options
from ..utils import parse_parameter_data, validate_api_path
from ._common import create_formatter, prepare_command

logger = logging.getLogger(__name__)


@app.command()
@cli_error_handler
def create(
    path: Annotated[str, typer.Argument(help="API path where to create")],
    data: Annotated[
        Optional[list[str]],
        typer.Option("-d", "--data", help="Data parameter (key=value, can be repeated)"),
    ] = None,
    json_file: Annotated[
        Optional[str], typer.Option("-f", "--json-file", help="JSON file with parameters")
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
    """Create new resources in the Proxmox API.

    Sends a POST request to create a resource. Parameters can be passed via:
    - -d/--data flags: repeatable key=value pairs
    - -f/--json-file: JSON file with bulk parameters

    Examples:
        # Create VM via individual parameters
        proxmox create /nodes/pve/qemu -d vmid=100 -d name=web-vm

        # Create VM from JSON file
        proxmox create /nodes/pve/qemu -f vm.json

        # Create with JSON output
        proxmox create /nodes/pve/qemu -d vmid=100 -d name=web-vm --json

        # Create storage with multiple parameters
        proxmox create /nodes/pve/storage \\
            -d storage=nfs-backup -d type=nfs \\
            -d server=10.0.0.5 -d path=/mnt/backup
    """
    ctx_obj = get_context_options()
    path = validate_api_path(path)

    params = parse_parameter_data(
        short_params=data,
        json_file=json_file,
    )

    config_mgr, bridge = prepare_command(ctx_obj)
    result = bridge.post(path, params)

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
        "action": "create",
        "path": path,
        "data": result,
    }
    formatter.print_output(payload)
    bridge.close()
