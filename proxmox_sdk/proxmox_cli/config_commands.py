"""Configuration profile management commands."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional
from urllib.parse import urlsplit

import typer

from proxmox_sdk.proxmox_cli.app import app
from proxmox_sdk.proxmox_cli.config import BackendConfig, ConfigManager
from proxmox_sdk.proxmox_cli.output import (
    OutputFormatter,
    get_context_options,
    resolve_output_format,
)


def _build_formatter(
    output: str | None,
    *,
    json_output: bool,
    yaml_output: bool,
    markdown_output: bool,
) -> OutputFormatter:
    """Build formatter from command options and inherited global CLI output settings."""
    ctx_obj = get_context_options()
    output_fmt = resolve_output_format(
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
        fallback=ctx_obj.get("output_format", "human"),
    )
    return OutputFormatter(format=output_fmt, colors=True)


def _parse_endpoint_url(endpoint_url: str) -> tuple[str, int]:
    """Parse endpoint URL-like input into host and port.

    Accepts values with or without scheme, for example:
    - https://pve.example.com:8006
    - pve.example.com:8006
    - pve.example.com
    """
    normalized = endpoint_url.strip()
    if not normalized:
        raise ValueError("Endpoint URL cannot be empty")

    if "://" not in normalized:
        normalized = f"https://{normalized}"

    parsed = urlsplit(normalized)
    if not parsed.hostname:
        raise ValueError(f"Invalid endpoint URL: {endpoint_url}")

    return parsed.hostname, parsed.port or 8006


@app.command("init")
def init_config(
    profile: Annotated[
        str, typer.Option("--profile", "-p", help="Profile name to create")
    ] = "default",
    service: Annotated[str, typer.Option("--service", help="Service type (PVE/PMG/PBS)")] = "PVE",
    force: Annotated[
        bool, typer.Option("--force", "-f", help="Overwrite profile without prompt")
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
    """Initialize CLI config for production and mock TUI usage.

    This command prompts for production endpoint/token information and
    automatically creates/updates a ``mock`` profile for fake-Proxmox usage
    without requiring any user-provided mock credentials.
    """
    service_upper = service.upper().strip()
    if service_upper not in {"PVE", "PMG", "PBS"}:
        typer.echo("Invalid service. Use one of: PVE, PMG, PBS", err=True)
        raise typer.Exit(code=1)

    ctx_obj = get_context_options()
    config_path = ctx_obj.get("config")

    mgr = ConfigManager()
    mgr.load_config(config_path)

    existing = mgr.profiles.get(profile)
    if existing is not None and not force:
        overwrite = typer.confirm(f"Profile '{profile}' already exists. Overwrite?", default=False)
        if not overwrite:
            typer.echo("Cancelled")
            raise typer.Exit(code=0)

    default_url = "https://proxmox.example.com:8006"
    if existing and existing.host:
        default_url = f"https://{existing.host}:{existing.port or 8006}"

    endpoint_url = typer.prompt("Proxmox API URL", default=default_url)
    try:
        host, port = _parse_endpoint_url(endpoint_url)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1)

    user = typer.prompt(
        "Proxmox token user (e.g. root@pam)",
        default=(existing.user if existing and existing.user else "root@pam"),
    )
    token_name = typer.prompt(
        "Proxmox API token name",
        default=(existing.token_name if existing and existing.token_name else "cli-api"),
    )
    token_value = typer.prompt(
        "Proxmox API token value",
        hide_input=True,
    )
    verify_ssl = typer.confirm(
        "Validate SSL certificates?",
        default=(existing.verify_ssl if existing else True),
    )

    production_cfg = BackendConfig(
        name=profile,
        backend="https",
        host=host,
        port=port,
        service=service_upper,
        user=user,
        token_name=token_name,
        token_value=token_value,
        verify_ssl=verify_ssl,
    )
    mgr.add_profile(profile, production_cfg)

    # Always guarantee a credentials-free mock profile for fake Proxmox usage.
    mgr.add_profile(
        "mock",
        BackendConfig(
            name="mock",
            backend="mock",
            service=service_upper,
            custom={"version": "latest"},
        ),
    )

    mgr.set_default_profile(profile)
    mgr.save_config(config_path)

    formatter = _build_formatter(
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )
    save_target = (
        Path(config_path).expanduser() if config_path else ConfigManager.DEFAULT_CONFIG_PATHS[0]
    )
    payload = {
        "status": "success",
        "action": "init",
        "config_path": str(save_target),
        "default_profile": profile,
        "production": {
            "profile": profile,
            "backend": "https",
            "host": host,
            "port": port,
            "user": user,
            "token_name": token_name,
            "verify_ssl": verify_ssl,
            "service": service_upper,
        },
        "mock": {
            "profile": "mock",
            "backend": "mock",
            "service": service_upper,
            "note": "Mock TUI is ready with fake Proxmox backend and requires no endpoint/token input.",
        },
    }
    formatter.print_output(payload)


@app.command()
def config_list(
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
    """List all available configuration profiles.

    Example:
        proxmox config-list
    """
    mgr = ConfigManager()
    mgr.load_config()
    profiles = mgr.list_profiles()
    formatter = _build_formatter(
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )

    if not profiles:
        formatter.print_output({"profiles": []})
        return

    payload = [
        {
            "name": profile.name,
            "backend": profile.backend or "https",
            "host": profile.host or "localhost",
            "user": profile.user or "unknown",
            "service": profile.service,
        }
        for profile in profiles
    ]
    formatter.print_output(payload)


@app.command()
def config_show(
    profile: Annotated[str, typer.Argument(help="Profile name")] = "default",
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
    """Show configuration for a specific profile.

    Example:
        proxmox config-show default
        proxmox config-show staging
    """
    mgr = ConfigManager()
    mgr.load_config()
    formatter = _build_formatter(
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )
    config = mgr.get_profile(profile)

    if not config:
        typer.echo(f"Profile not found: {profile}", err=True)
        raise typer.Exit(code=1)

    payload = {
        "profile": profile,
        "backend": config.backend or "https",
        "host": config.host or "localhost",
        "port": config.port or 8006,
        "user": config.user or "(not set)",
        "token_name": config.token_name or "(not set)",
        "service": config.service or "PVE",
        "verify_ssl": config.verify_ssl if hasattr(config, "verify_ssl") else True,
        "timeout_seconds": config.timeout if hasattr(config, "timeout") else 60,
    }
    formatter.print_output(payload)


@app.command()
def config_add(
    name: Annotated[str, typer.Argument(help="Profile name")],
    backend: Annotated[str, typer.Option(help="Backend type")] = "https",
    *,
    host: Annotated[str, typer.Option(prompt=True, help="Host address")],
    port: Annotated[int, typer.Option(help="Port number")] = 8006,
    user: Annotated[Optional[str], typer.Option(help="Username")] = None,
    token_name: Annotated[Optional[str], typer.Option(help="Token name")] = None,
    token_value: Annotated[Optional[str], typer.Option(help="Token value")] = None,
    service: Annotated[str, typer.Option(help="Service type (PVE/PMG/PBS)")] = "PVE",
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
    """Add a new configuration profile.

    Example:
        proxmox config-add staging --host proxmox-staging.example.com --user admin@pam
        proxmox config-add prod --backend https --host proxmox.example.com --token-name api-token
    """
    mgr = ConfigManager()
    mgr.load_config()

    config = BackendConfig(
        name=name,
        backend=backend,
        host=host,
        port=port,
        user=user,
        token_name=token_name,
        token_value=token_value,
        service=service,
    )

    mgr.add_profile(name, config)
    mgr.save_config()

    formatter = _build_formatter(
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )
    payload = {
        "status": "success",
        "action": "config-add",
        "profile": name,
        "backend": backend,
        "host": host,
        "port": port,
        "user": user,
    }
    formatter.print_output(payload)


@app.command()
def config_remove(
    name: Annotated[str, typer.Argument(help="Profile name")],
    force: Annotated[bool, typer.Option("--force", "-f", help="Skip confirmation")] = False,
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
    """Remove a configuration profile.

    Example:
        proxmox config-remove staging
        proxmox config-remove staging --force
    """
    if not force:
        if not typer.confirm(f"Remove profile '{name}'?"):
            typer.echo("Cancelled")
            return

    mgr = ConfigManager()
    mgr.load_config()
    mgr.remove_profile(name)
    mgr.save_config()

    formatter = _build_formatter(
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )
    formatter.print_output({"status": "success", "action": "config-remove", "profile": name})


@app.command()
def config_set_default(
    name: Annotated[str, typer.Argument(help="Profile name to set as default")],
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
    """Set the default profile.

    Example:
        proxmox config-set-default staging
    """
    mgr = ConfigManager()
    mgr.load_config()
    mgr.set_default_profile(name)
    mgr.save_config()

    formatter = _build_formatter(
        output,
        json_output=json_output,
        yaml_output=yaml_output,
        markdown_output=markdown_output,
    )
    formatter.print_output({"status": "success", "action": "config-set-default", "profile": name})
