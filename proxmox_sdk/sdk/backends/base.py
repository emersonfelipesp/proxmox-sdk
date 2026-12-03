"""Abstract backend base class and capability protocols for the Proxmox SDK."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Protocol, runtime_checkable

from proxmox_sdk.sdk.response import ResponseEnvelope


class AbstractBackend(ABC):
    """Abstract base class that all SDK backends must subclass.

    Backends are responsible for executing API calls — they know how to reach
    the Proxmox service (HTTPS, SSH, local pvesh, or in-memory mock) and
    how to authenticate.  The ``ProxmoxResource`` navigation layer calls
    ``request()`` and never interacts with the transport directly.
    """

    @abstractmethod
    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> Any:
        """Execute a Proxmox API call.

        Args:
            method: HTTP verb — GET, POST, PUT, PATCH, DELETE.
            path: Full API path including prefix, e.g. ``/api2/json/nodes``.
            params: Query parameters (used by GET/DELETE).
            data: Request body (used by POST/PUT/PATCH).

        Returns:
            Unwrapped response data (Proxmox ``data`` field extracted).

        Raises:
            ResourceException: API returned HTTP >= 400.
            AuthenticationError: Authentication failed.
        """

    @abstractmethod
    async def close(self) -> None:
        """Release held resources (sessions, connections, threads)."""

    async def request_envelope(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> ResponseEnvelope[Any]:
        """Execute a request and return data with available response attributes.

        Backends that cannot expose their transport envelope inherit this
        compatibility implementation and return an empty attribute mapping.
        """
        result = await self.request(method, path, params=params, data=data)
        return ResponseEnvelope(data=result, attributes={})


@runtime_checkable
class TicketCapableBackend(Protocol):
    """Capability protocol for backends that can expose Proxmox auth tokens.

    Only the HTTPS backend with ticket/password auth satisfies this — other
    transports (mock, local pvesh, SSH) have no ticket to surface. Callers
    that need the auth ticket and CSRF token should accept
    :class:`TicketCapableBackend` (not :class:`AbstractBackend`) and let
    structural typing exclude the unsupported transports at the type-check
    boundary, instead of relying on a runtime ``RuntimeError``.
    """

    async def get_tokens(self) -> tuple[str, str]:
        """Return ``(ticket, csrf_token)`` for the active Proxmox session."""
        ...


@runtime_checkable
class BoundedResponseBackend(Protocol):
    """Backend capability for enforcing a byte limit before materialization.

    HTTP implementations must refuse every 3xx response before reading its
    body. They must never follow redirects, so authentication material cannot
    be forwarded to another origin outside the bounded-response contract.
    """

    async def request_bounded(
        self,
        method: str,
        path: str,
        *,
        max_response_bytes: int,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> Any:
        """Execute a request while enforcing a response byte limit.

        Raises:
            ProxmoxRedirectError: The endpoint returned an HTTP redirect.
        """
        ...


@runtime_checkable
class BoundedResponseEnvelopeBackend(Protocol):
    """Backend capability for bounded reads that preserve response attributes."""

    async def request_bounded_envelope(
        self,
        method: str,
        path: str,
        *,
        max_response_bytes: int,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> ResponseEnvelope[Any]:
        """Execute a bounded request and preserve its response envelope."""
        ...


__all__ = [
    "AbstractBackend",
    "BoundedResponseBackend",
    "BoundedResponseEnvelopeBackend",
    "TicketCapableBackend",
]
