"""Typed response containers for opt-in Proxmox envelope access."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Generic, Mapping, TypeVar

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class ResponseEnvelope(Generic[T]):
    """A Proxmox response payload and its response-level attributes.

    The normal SDK request path continues to return only ``data``. Callers
    that explicitly request an envelope receive the same data together with
    every other top-level response field, such as PVE network ``changes``.
    """

    data: T
    attributes: Mapping[str, Any]

    @classmethod
    def from_raw(cls, raw: Any) -> ResponseEnvelope[Any]:
        """Build an envelope from raw Proxmox JSON or an unwrapped value."""
        if isinstance(raw, dict) and "data" in raw:
            attributes = {key: value for key, value in raw.items() if key != "data"}
            return cls(data=raw["data"], attributes=attributes)
        return cls(data=raw, attributes={})


__all__ = ["ResponseEnvelope"]
