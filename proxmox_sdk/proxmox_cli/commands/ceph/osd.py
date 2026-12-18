"""Ceph OSD, CRUSH rule, and log commands."""

from __future__ import annotations

from typing import Annotated, Any, Optional

import typer

from ._common import _run_get


def osds(
    node: Annotated[str, typer.Argument(help="Proxmox node name.")],
    output: Annotated[Optional[str], typer.Option("--output", "-o", help="Output format.")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List Ceph OSDs on a node."""
    _run_get(
        f"/nodes/{node}/ceph/osd",
        params=None,
        output=output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )


def osd(
    node: Annotated[str, typer.Argument(help="Proxmox node name.")],
    osdid: Annotated[str, typer.Argument(help="OSD id (numeric).")],
    output: Annotated[Optional[str], typer.Option("--output", "-o", help="Output format.")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Show a single Ceph OSD on a node."""
    _run_get(
        f"/nodes/{node}/ceph/osd/{osdid}",
        params=None,
        output=output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )


def rules(
    node: Annotated[str, typer.Argument(help="Proxmox node name.")],
    output: Annotated[Optional[str], typer.Option("--output", "-o", help="Output format.")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List CRUSH rules on a node."""
    _run_get(
        f"/nodes/{node}/ceph/rules",
        params=None,
        output=output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )


def log_cmd(
    node: Annotated[str, typer.Argument(help="Proxmox node name.")],
    limit: Annotated[
        Optional[int], typer.Option("--limit", "-l", help="Max log lines to return.")
    ] = None,
    start: Annotated[
        Optional[int], typer.Option("--start", help="Starting offset (0-based).")
    ] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o", help="Output format.")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Show recent Ceph log lines on a node."""
    params: dict[str, Any] = {}
    if limit is not None:
        params["limit"] = limit
    if start is not None:
        params["start"] = start
    _run_get(
        f"/nodes/{node}/ceph/log",
        params=params or None,
        output=output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )


def register(ceph_app: typer.Typer) -> None:
    ceph_app.command("osds")(osds)
    ceph_app.command("osd")(osd)


def register_tail(ceph_app: typer.Typer) -> None:
    ceph_app.command("rules")(rules)
    ceph_app.command("log")(log_cmd)
