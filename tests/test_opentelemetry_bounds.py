"""Declared OpenTelemetry bounds must exclude releases that break the server telemetry imports."""

from __future__ import annotations

import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
BOUNDED = {"opentelemetry-api", "opentelemetry-sdk", "opentelemetry-exporter-otlp-proto-http"}
FIRST_INCOMPATIBLE = Version("1.46.0")


def _requirements() -> dict[str, list[Requirement]]:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    groups = {"dependencies": project["dependencies"]}
    for extra in ("otel", "all"):
        groups[extra] = project["optional-dependencies"][extra]
    return {name: [Requirement(text) for text in reqs] for name, reqs in groups.items()}


def test_core_dependencies_bound_every_opentelemetry_distribution() -> None:
    core = {req.name for req in _requirements()["dependencies"]}
    assert BOUNDED <= core


def test_every_declared_opentelemetry_requirement_excludes_1_46() -> None:
    seen = 0
    for group, reqs in _requirements().items():
        for req in reqs:
            if req.name in BOUNDED:
                seen += 1
                assert FIRST_INCOMPATIBLE not in req.specifier, (group, str(req))
                assert Version("1.45.0") in req.specifier, (group, str(req))
    assert seen == 3 * len(BOUNDED)


def test_bound_is_still_required_by_the_private_logs_import() -> None:
    source = (ROOT / "proxmox_sdk" / "server_telemetry.py").read_text(encoding="utf-8")
    assert "from opentelemetry._logs._internal import ProxyLoggerProvider" in source, (
        "server_telemetry no longer uses the pre-1.46 private logs path; "
        "re-evaluate the OpenTelemetry upper bound in pyproject.toml"
    )
