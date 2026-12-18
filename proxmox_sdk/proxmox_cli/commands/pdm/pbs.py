"""PDM commands for registered PBS remotes."""

from __future__ import annotations

from typing import Annotated, Any, Optional

import typer

from ._bridge import _format_options, _run_request

pbs_app = typer.Typer(
    name="pbs", help="PDM operations on registered PBS remotes.", no_args_is_help=True
)
pbs_datastore_app = typer.Typer(name="datastore", help="PBS datastores.", no_args_is_help=True)
pbs_snapshot_app = typer.Typer(name="snapshot", help="PBS snapshots.", no_args_is_help=True)
pbs_node_app = typer.Typer(name="node", help="PBS node operations.", no_args_is_help=True)
pbs_tasks_app = typer.Typer(name="tasks", help="PBS tasks.", no_args_is_help=True)

pbs_app.add_typer(pbs_datastore_app, name="datastore")
pbs_app.add_typer(pbs_snapshot_app, name="snapshot")
pbs_app.add_typer(pbs_node_app, name="node")
pbs_app.add_typer(pbs_tasks_app, name="tasks")


# ---------------------------------------------------------------------------
# PBS commands
# ---------------------------------------------------------------------------


@pbs_datastore_app.command("list")
def pbs_datastore_list(
    remote: Annotated[str, typer.Argument()],
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List PBS datastores on a remote."""
    _run_request(
        "GET",
        f"/pbs/remotes/{remote}/datastores",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@pbs_datastore_app.command("rrddata")
def pbs_datastore_rrddata(
    remote: Annotated[str, typer.Argument()],
    store: Annotated[str, typer.Argument()],
    timeframe: Annotated[str, typer.Option("--timeframe")] = "hour",
    cf: Annotated[Optional[str], typer.Option("--cf")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Fetch RRD samples for a PBS datastore."""
    params: dict[str, Any] = {"timeframe": timeframe}
    if cf is not None:
        params["cf"] = cf
    _run_request(
        "GET",
        f"/pbs/remotes/{remote}/datastores/{store}/rrddata",
        params=params,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@pbs_snapshot_app.command("list")
def pbs_snapshot_list(
    remote: Annotated[str, typer.Argument()],
    store: Annotated[str, typer.Argument()],
    namespace: Annotated[Optional[str], typer.Option("--namespace", "--ns")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List snapshots in a PBS datastore."""
    params: dict[str, Any] = {}
    if namespace is not None:
        params["ns"] = namespace
    _run_request(
        "GET",
        f"/pbs/remotes/{remote}/datastores/{store}/snapshots",
        params=params or None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@pbs_node_app.command("rrddata")
def pbs_node_rrddata(
    remote: Annotated[str, typer.Argument()],
    timeframe: Annotated[str, typer.Option("--timeframe")] = "hour",
    cf: Annotated[Optional[str], typer.Option("--cf")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Fetch RRD samples for the PBS node."""
    params: dict[str, Any] = {"timeframe": timeframe}
    if cf is not None:
        params["cf"] = cf
    _run_request(
        "GET",
        f"/pbs/remotes/{remote}/node/rrddata",
        params=params,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@pbs_tasks_app.command("list")
def pbs_tasks_list(
    remote: Annotated[str, typer.Argument()],
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List tasks on a PBS remote."""
    _run_request(
        "GET",
        f"/pbs/remotes/{remote}/tasks",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@pbs_tasks_app.command("status")
def pbs_tasks_status(
    remote: Annotated[str, typer.Argument()],
    upid: Annotated[str, typer.Argument()],
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Show the status of a PBS task."""
    _run_request(
        "GET",
        f"/pbs/remotes/{remote}/tasks/{upid}/status",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )
