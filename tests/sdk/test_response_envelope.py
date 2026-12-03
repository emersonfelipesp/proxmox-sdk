"""Opt-in response envelope contracts for dynamic SDK resources."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from proxmox_sdk.sdk.backends._cli_base import CliResponse, CommandBaseBackend
from proxmox_sdk.sdk.backends.base import AbstractBackend
from proxmox_sdk.sdk.backends.https import HttpsBackend
from proxmox_sdk.sdk.exceptions import BackendNotAvailableError
from proxmox_sdk.sdk.resource import ProxmoxResource
from proxmox_sdk.sdk.response import ResponseEnvelope
from proxmox_sdk.sdk.sync import SyncProxmoxResource
from proxmox_sdk.telemetry import TracingBackend

PVE_NETWORK_RESPONSE = {
    "data": [{"iface": "vmbr1", "type": "bridge", "bridge_vlan_aware": 1}],
    "changes": """--- /etc/network/interfaces
+++ /etc/network/interfaces.new
@@ -8,3 +8,5 @@
 iface vmbr1 inet manual
+\tbridge-vlan-aware yes
+\tbridge-vids 2-4094
""",
}


class _JsonResponse:
    status = 200
    reason = "OK"
    headers: dict[str, str] = {}

    def __init__(self, payload: Any) -> None:
        self.payload = payload

    async def json(self, **_kwargs: Any) -> Any:
        return self.payload

    async def text(self) -> str:
        return json.dumps(self.payload)


class _DataBackend(AbstractBackend):
    def __init__(self, data: Any) -> None:
        self.data = data

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> Any:
        return self.data

    async def close(self) -> None:
        return None


class _BoundedEnvelopeBackend(_DataBackend):
    def __init__(self, envelope: ResponseEnvelope[Any]) -> None:
        super().__init__(envelope.data)
        self.envelope = envelope
        self.call: tuple[str, str, int, dict[str, Any] | None] | None = None

    async def request_bounded_envelope(
        self,
        method: str,
        path: str,
        *,
        max_response_bytes: int,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> ResponseEnvelope[Any]:
        assert data is None
        self.call = (method, path, max_response_bytes, params)
        return self.envelope


@pytest.mark.asyncio
async def test_https_envelope_preserves_real_pve_response_attributes() -> None:
    response = _JsonResponse(PVE_NETWORK_RESPONSE)

    result = await HttpsBackend._handle_response(  # type: ignore[arg-type]
        object(),
        response,
        "GET",
        "/api2/json/nodes/pve1/network",
        preserve_envelope=True,
    )

    assert result.data == PVE_NETWORK_RESPONSE["data"]
    assert result.attributes == {"changes": PVE_NETWORK_RESPONSE["changes"]}


@pytest.mark.asyncio
async def test_https_default_response_remains_unwrapped() -> None:
    response = _JsonResponse(PVE_NETWORK_RESPONSE)

    result = await HttpsBackend._handle_response(  # type: ignore[arg-type]
        object(),
        response,
        "GET",
        "/api2/json/nodes/pve1/network",
    )

    assert result == PVE_NETWORK_RESPONSE["data"]


def test_cli_envelope_preserves_attributes_and_default_parser_does_not() -> None:
    response = CliResponse(
        status_code=200,
        exit_code=0,
        content=json.dumps(PVE_NETWORK_RESPONSE).encode(),
    )
    backend = object.__new__(CommandBaseBackend)

    envelope = backend._parse_response_envelope(response, "GET", "/nodes/pve1/network")

    assert envelope.data == PVE_NETWORK_RESPONSE["data"]
    assert envelope.attributes == {"changes": PVE_NETWORK_RESPONSE["changes"]}
    assert backend._parse_response(response, "GET", "/nodes/pve1/network") == envelope.data


@pytest.mark.asyncio
async def test_default_backend_envelope_has_empty_attributes() -> None:
    resource = ProxmoxResource("/api2/json/nodes", _DataBackend([{"node": "pve1"}]))

    envelope = await resource.get_envelope()

    assert envelope == ResponseEnvelope(data=[{"node": "pve1"}], attributes={})


@pytest.mark.asyncio
async def test_absent_response_attribute_is_compatible() -> None:
    response = _JsonResponse({"data": PVE_NETWORK_RESPONSE["data"]})

    envelope = await HttpsBackend._handle_response(  # type: ignore[arg-type]
        object(),
        response,
        "GET",
        "/api2/json/nodes/pve1/network",
        preserve_envelope=True,
    )

    assert envelope.attributes == {}


@pytest.mark.asyncio
async def test_bounded_envelope_dispatches_limit_and_filtered_parameters() -> None:
    expected = ResponseEnvelope(
        data=PVE_NETWORK_RESPONSE["data"],
        attributes={"changes": PVE_NETWORK_RESPONSE["changes"]},
    )
    backend = _BoundedEnvelopeBackend(expected)
    resource = ProxmoxResource("/api2/json/nodes/pve1/network", backend)

    result = await resource.get_envelope_bounded(131_072, type="bridge", unused=None)

    assert result == expected
    assert backend.call == (
        "GET",
        "/api2/json/nodes/pve1/network",
        131_072,
        {"type": "bridge"},
    )


@pytest.mark.asyncio
async def test_bounded_envelope_rejects_unsupported_backend() -> None:
    resource = ProxmoxResource("/api2/json/nodes", _DataBackend([]))

    with pytest.raises(BackendNotAvailableError, match="bounded response envelopes"):
        await resource.get_envelope_bounded(1024)


def test_sync_resource_exposes_envelope_and_bounded_envelope() -> None:
    expected = ResponseEnvelope(data=[{"node": "pve1"}], attributes={"total": 1})
    backend = _BoundedEnvelopeBackend(expected)
    resource = ProxmoxResource("/api2/json/nodes", backend)
    loop = asyncio.new_event_loop()
    sync_resource = SyncProxmoxResource(resource, loop)
    try:
        assert sync_resource.get_envelope().data == expected.data
        assert sync_resource.get_envelope().attributes == {}
        assert sync_resource.get_envelope_bounded(4096) == expected
    finally:
        loop.close()


@pytest.mark.asyncio
async def test_tracing_backend_forwards_bounded_envelopes() -> None:
    expected = ResponseEnvelope(data=[{"node": "pve1"}], attributes={"total": 1})
    inner = _BoundedEnvelopeBackend(expected)
    backend = TracingBackend(inner, backend_name="test", service_name="PVE")

    result = await backend.request_bounded_envelope(
        "GET",
        "/api2/json/nodes",
        max_response_bytes=4096,
    )

    assert result == expected
