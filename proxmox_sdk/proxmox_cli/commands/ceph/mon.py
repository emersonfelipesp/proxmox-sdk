"""Ceph monitor, manager, and MDS commands."""

from __future__ import annotations

from typing import Annotated, Optional

import typer

from ._common import _run_get


def monitors(
    node: Annotated[str, typer.Argument(help="Proxmox node name.")],
    output: Annotated[Optional[str], typer.Option("--output", "-o", help="Output format.")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List Ceph monitors on a node."""
    _run_get(
        f"/nodes/{node}/ceph/mon",
        params=None,
        output=output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )


def managers(
    node: Annotated[str, typer.Argument(help="Proxmox node name.")],
    output: Annotated[Optional[str], typer.Option("--output", "-o", help="Output format.")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List Ceph managers on a node."""
    _run_get(
        f"/nodes/{node}/ceph/mgr",
        params=None,
        output=output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )


def mds(
    node: Annotated[str, typer.Argument(help="Proxmox node name.")],
    output: Annotated[Optional[str], typer.Option("--output", "-o", help="Output format.")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List Ceph metadata servers on a node."""
    _run_get(
        f"/nodes/{node}/ceph/mds",
        params=None,
        output=output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )


def register(ceph_app: typer.Typer) -> None:
    ceph_app.command("monitors")(monitors)
    ceph_app.command("managers")(managers)
    ceph_app.command("mds")(mds)
