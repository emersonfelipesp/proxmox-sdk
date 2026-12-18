"""Ceph pool commands."""

from __future__ import annotations

from typing import Annotated, Optional

import typer

from ._common import _run_get


def pools(
    node: Annotated[str, typer.Argument(help="Proxmox node name.")],
    output: Annotated[Optional[str], typer.Option("--output", "-o", help="Output format.")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List Ceph pools on a node."""
    _run_get(
        f"/nodes/{node}/ceph/pool",
        params=None,
        output=output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )


def pool(
    node: Annotated[str, typer.Argument(help="Proxmox node name.")],
    name: Annotated[str, typer.Argument(help="Pool name.")],
    output: Annotated[Optional[str], typer.Option("--output", "-o", help="Output format.")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Show a single Ceph pool on a node."""
    _run_get(
        f"/nodes/{node}/ceph/pool/{name}",
        params=None,
        output=output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )


def register(ceph_app: typer.Typer) -> None:
    ceph_app.command("pools")(pools)
    ceph_app.command("pool")(pool)
