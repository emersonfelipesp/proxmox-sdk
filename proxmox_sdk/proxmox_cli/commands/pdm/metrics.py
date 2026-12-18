"""PDM metric collection commands."""

from __future__ import annotations

from typing import Annotated, Optional

import typer

from ._bridge import _format_options, _run_request

metrics_app = typer.Typer(name="metrics", help="Metric collection.", no_args_is_help=True)


@metrics_app.command("status")
def metrics_status(
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Show metric collection status."""
    _run_request(
        "GET",
        "/config/metrics/status",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@metrics_app.command("trigger")
def metrics_trigger(
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Manually trigger metric collection."""
    _run_request(
        "POST",
        "/config/metrics/trigger",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )
