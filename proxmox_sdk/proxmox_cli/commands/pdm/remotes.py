"""PDM remote commands."""

from __future__ import annotations

from typing import Annotated, Any, Optional

import typer

from ._bridge import _format_options, _run_request

remote_app = typer.Typer(name="remote", help="Manage PDM remotes.", no_args_is_help=True)


# ---------------------------------------------------------------------------
# Remote commands
# ---------------------------------------------------------------------------


@remote_app.command("list")
def remote_list(
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List registered PDM remotes."""
    _run_request(
        "GET",
        "/remotes",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@remote_app.command("version")
def remote_version(
    remote: Annotated[str, typer.Argument(help="Remote id.")],
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Query the version of a registered remote."""
    _run_request(
        "GET",
        f"/remotes/{remote}/version",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@remote_app.command("add")
def remote_add(
    id: Annotated[str, typer.Argument(help="Remote id.")],
    type: Annotated[str, typer.Option("--type", "-t", help="Remote type (pve or pbs).")],
    authid: Annotated[Optional[str], typer.Option("--authid")] = None,
    token: Annotated[Optional[str], typer.Option("--token")] = None,
    fingerprint: Annotated[Optional[str], typer.Option("--fingerprint")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Register a new PVE or PBS remote with PDM."""
    params: dict[str, Any] = {"id": id, "type": type}
    if authid is not None:
        params["authid"] = authid
    if token is not None:
        params["token"] = token
    if fingerprint is not None:
        params["fingerprint"] = fingerprint
    _run_request(
        "POST",
        "/remotes",
        params=params,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@remote_app.command("update")
def remote_update(
    remote: Annotated[str, typer.Argument(help="Remote id.")],
    token: Annotated[Optional[str], typer.Option("--token")] = None,
    fingerprint: Annotated[Optional[str], typer.Option("--fingerprint")] = None,
    authid: Annotated[Optional[str], typer.Option("--authid")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Update a registered remote."""
    params: dict[str, Any] = {}
    if token is not None:
        params["token"] = token
    if fingerprint is not None:
        params["fingerprint"] = fingerprint
    if authid is not None:
        params["authid"] = authid
    _run_request(
        "PUT",
        f"/remotes/{remote}",
        params=params or None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@remote_app.command("remove")
def remote_remove(
    remote: Annotated[str, typer.Argument(help="Remote id.")],
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Unregister a remote."""
    _run_request(
        "DELETE",
        f"/remotes/{remote}",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )
