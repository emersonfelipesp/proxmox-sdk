"""Tests for the mode-dispatch registry in :mod:`proxmox_sdk.routes.modes`."""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from proxmox_sdk.proxmox.config import ProxmoxConfig
from proxmox_sdk.routes.modes import MODE_REGISTRARS, register_mode


def test_mock_and_real_modes_are_registered() -> None:
    assert "mock" in MODE_REGISTRARS
    assert "real" in MODE_REGISTRARS


@pytest.fixture
def restore_registry() -> Iterator[None]:
    snapshot = dict(MODE_REGISTRARS)
    yield
    MODE_REGISTRARS.clear()
    MODE_REGISTRARS.update(snapshot)


def test_register_mode_decorator_adds_to_registry(restore_registry: None) -> None:
    @register_mode("custom-test-mode")
    def _registrar(
        app: FastAPI,
        config: ProxmoxConfig,
        *,
        version_tag: str,
        openapi_document: Any,
    ) -> dict[str, Any]:
        return {"mode": "custom-test-mode", "version_tag": version_tag}

    assert MODE_REGISTRARS["custom-test-mode"] is _registrar
    result = MODE_REGISTRARS["custom-test-mode"](
        FastAPI(),
        ProxmoxConfig.from_env(),
        version_tag="9.2",
        openapi_document={},
    )
    assert result == {"mode": "custom-test-mode", "version_tag": "9.2"}


def test_real_mode_missing_url_registers_error_endpoint() -> None:
    """When real-mode config is invalid, the registrar registers /api2/json."""
    app = FastAPI()
    config = ProxmoxConfig(
        api_mode="real",
        api_url="",  # missing — triggers ValueError
        token_id=None,
        token_secret=None,
        username=None,
        password=None,
        verify_ssl=True,
        service="PVE",
        backend="https",
    )

    info = MODE_REGISTRARS["real"](
        app,
        config,
        version_tag="latest",
        openapi_document={"openapi": "3.0.0", "paths": {}},
    )
    assert info == {}

    client = TestClient(app)
    response = client.get("/api2/json")
    assert response.status_code == 200
    payload = response.json()
    assert payload["error"] == "Invalid configuration for real API mode"
    assert "PROXMOX_API_URL" in payload["detail"]


def test_unknown_mode_in_main_falls_through_silently() -> None:
    """``_register_mode_routes`` should be a no-op for unknown modes."""
    from proxmox_sdk import main as main_module

    app = FastAPI()
    config = dataclasses.replace(ProxmoxConfig.from_env(), api_mode="nonexistent-mode")
    route_info: dict[str, Any] = {}

    main_module._register_mode_routes(
        app,
        config,
        route_info,
        version_tag="latest",
        openapi_doc={"openapi": "3.0.0", "paths": {}},
    )

    assert route_info == {}


def _valid_real_config() -> ProxmoxConfig:
    return ProxmoxConfig(
        api_mode="real",
        api_url="https" + "://pve.invalid:8006",
        token_id="root@pam!ci",
        token_secret="00000000-0000-0000-0000-000000000000",
        username=None,
        password=None,
        verify_ssl=True,
        service="PVE",
        backend="https",
    )


def test_real_mode_registrar_builds_and_runs_startup_version_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real-mode registration must build on current FastAPI and run its startup check once."""
    from proxmox_sdk.proxmox.client import ProxmoxClient

    calls: list[str] = []

    async def fake_get(self: Any, path: str, *args: Any, **kwargs: Any) -> dict[str, str]:
        calls.append(path)
        return {"version": "9.3.0"}

    monkeypatch.setattr(ProxmoxClient, "get", fake_get)
    app = FastAPI()
    info = MODE_REGISTRARS["real"](
        app, _valid_real_config(), version_tag="latest", openapi_document=None
    )
    assert info["route_count"] > 0
    assert calls == []

    with TestClient(app):
        pass

    assert calls == ["/api2/json/version"]


def test_create_app_real_mode_runs_startup_version_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The shipped application factory must build in real mode and run its startup check."""
    from proxmox_sdk.main import create_app
    from proxmox_sdk.proxmox.client import ProxmoxClient

    calls: list[str] = []

    async def fake_get(self: Any, path: str, *args: Any, **kwargs: Any) -> dict[str, str]:
        calls.append(path)
        return {"version": "9.3.0"}

    monkeypatch.setattr(ProxmoxClient, "get", fake_get)
    monkeypatch.setenv("PROXMOX_API_MODE", "real")
    monkeypatch.setenv("PROXMOX_API_URL", "https" + "://pve.invalid:8006")
    monkeypatch.setenv("PROXMOX_API_TOKEN_ID", "root@pam!ci")
    monkeypatch.setenv("PROXMOX_API_TOKEN_SECRET", "00000000-0000-0000-0000-000000000000")

    app = create_app()
    assert calls == []
    with TestClient(app):
        pass
    assert calls == ["/api2/json/version"]
