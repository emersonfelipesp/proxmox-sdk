"""Main CLI entry point."""

from __future__ import annotations

import logging
from typing import Annotated, Literal, Optional

import typer

# Import new CLI modules for registration
from . import batch, commands, completion, config_commands, doc_commands, performance  # noqa: F401
from .app import app, setup_logging
from .exceptions import ProxmoxCLIError
from .output import publish_context_options, resolve_output_format

logger = logging.getLogger(__name__)

cli = app


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: Annotated[
        Optional[bool], typer.Option("--version", help="Show version and exit")
    ] = None,
    verbose: Annotated[
        bool, typer.Option("--verbose", "-v", help="Enable verbose logging")
    ] = False,
    quiet: Annotated[
        bool, typer.Option("--quiet", "-q", help="Suppress non-essential output")
    ] = False,
    config: Annotated[
        Optional[str], typer.Option("--config", "-c", help="Path to configuration file")
    ] = None,
    backend: Annotated[
        Optional[str],
        typer.Option(
            "--backend", "-b", help="Backend to use (https, ssh_paramiko, openssh, local, mock)"
        ),
    ] = None,
    host: Annotated[
        Optional[str], typer.Option("--host", "-H", help="Proxmox host address")
    ] = None,
    user: Annotated[
        Optional[str], typer.Option("--user", "-U", help="Username or token name")
    ] = None,
    password: Annotated[
        Optional[str], typer.Option("--password", "-P", help="Password (insecure, prefer token)")
    ] = None,
    token_value: Annotated[
        Optional[str], typer.Option("--token-value", help="API token value")
    ] = None,
    port: Annotated[Optional[int], typer.Option("--port", help="API port (default: 8006)")] = None,
    service: Annotated[
        Literal["PVE", "PMG", "PBS", "PDM"],
        typer.Option("--service", "-S", help="Proxmox service type"),
    ] = "PVE",
    output_format: Annotated[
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
    """Proxmox CLI - A pvesh-like command-line interface for Proxmox API."""
    setup_logging(verbose=verbose, quiet=quiet)

    # Show version if requested
    if version:
        from proxmox_sdk.proxmox_cli import __version__

        typer.echo(f"proxmox-cli version {__version__}")
        raise typer.Exit()

    # No subcommand provided - show help
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit()

    # Store global options in context for subcommands
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose
    ctx.obj["quiet"] = quiet
    ctx.obj["config"] = config
    ctx.obj["backend"] = backend
    ctx.obj["host"] = host
    ctx.obj["user"] = user
    ctx.obj["password"] = password
    if password:
        logger.warning(
            "Password provided via --password flag is visible in process history. "
            "Consider using PROXMOX_CLI_PASSWORD environment variable instead for better security."
        )
    ctx.obj["token_value"] = token_value
    ctx.obj["port"] = port
    ctx.obj["service"] = service
    ctx.obj["output_format"] = resolve_output_format(
        output_format,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
        fallback="human",
    )
    publish_context_options(ctx)


def cli_main() -> None:
    """Main entry point for CLI."""
    try:
        app()
    except KeyboardInterrupt:
        typer.echo("\nInterrupted", err=True)
        raise typer.Exit(code=130)
    except Exception as e:
        if isinstance(e, ProxmoxCLIError):
            typer.echo(f"Error: {e.message}", err=True)
            raise typer.Exit(code=e.exit_code)
        raise


if __name__ == "__main__":
    cli_main()
