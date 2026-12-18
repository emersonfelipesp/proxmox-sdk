"""Global CLI options reach helpers for one invocation and never leak to the next."""

from __future__ import annotations

from typing import Any, Optional

import typer
from typer.testing import CliRunner

from proxmox_sdk.proxmox_cli.cli import app
from proxmox_sdk.proxmox_cli.output import get_context_options, publish_context_options


def _probe_app(seen: list[dict[str, Any]]) -> typer.Typer:
    probe = typer.Typer()

    @probe.callback()
    def root(
        ctx: typer.Context,
        backend: Optional[str] = typer.Option(None, "--backend"),
    ) -> None:
        ctx.obj = {"backend": backend}
        publish_context_options(ctx)

    @probe.command()
    def show() -> None:
        seen.append(dict(get_context_options()))

    return probe


def test_helper_sees_root_options_during_invocation() -> None:
    seen: list[dict[str, Any]] = []
    result = CliRunner().invoke(_probe_app(seen), ["--backend", "mock", "show"])
    assert result.exit_code == 0, result.output
    assert seen == [{"backend": "mock"}]


def test_options_do_not_leak_into_next_invocation() -> None:
    seen: list[dict[str, Any]] = []
    probe = _probe_app(seen)
    runner = CliRunner()
    assert runner.invoke(probe, ["--backend", "mock", "show"]).exit_code == 0
    assert get_context_options() == {}
    assert runner.invoke(probe, ["show"]).exit_code == 0
    assert seen == [{"backend": "mock"}, {"backend": None}]


def test_real_cli_resets_options_after_invocation() -> None:
    result = CliRunner().invoke(app, ["--backend", "mock", "ceph", "status", "--json"])
    assert result.exit_code == 0, result.output
    assert get_context_options() == {}
