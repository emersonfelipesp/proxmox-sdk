"""Async HTTPS backend for the Proxmox SDK (aiohttp-based)."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import posixpath
import re
import ssl
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlsplit, urlunsplit

import aiohttp

from proxmox_sdk.sdk.auth.base import AuthStrategy, EnsurableAuthStrategy
from proxmox_sdk.sdk.backends.base import AbstractBackend
from proxmox_sdk.sdk.exceptions import (
    ProxmoxConnectionError,
    ProxmoxRedirectError,
    ProxmoxTimeoutError,
    ResourceException,
    ResponseTooLargeError,
    UnsupportedResponseEncodingError,
)
from proxmox_sdk.sdk.resource import _filter_none
from proxmox_sdk.sdk.response import ResponseEnvelope

if TYPE_CHECKING:
    from proxmox_sdk.proxmox.config import ProxmoxConfig
    from proxmox_sdk.sdk.auth.ticket import TicketAuth
    from proxmox_sdk.sdk.services import ServiceConfig

logger = logging.getLogger(__name__)

# Files larger than this use streaming multipart encoding.
STREAMING_SIZE_THRESHOLD = 10 * 1024 * 1024  # 10 MiB

_IPV6_BARE = re.compile(r"^[0-9a-fA-F:]+$")
_IPV6_BRACKETED = re.compile(r"^\[([^\]]+)\](?::(\d+))?$")
_HOST_WITH_PORT = re.compile(r"^([^:\[]+):(\d+)$")


def _parse_host(host: str, default_port: int) -> tuple[str, int]:
    """Parse a host string into (normalised_netloc, port).

    Handles:
    - Plain hostname: ``pve.example.com`` → ``(pve.example.com, default_port)``
    - host:port: ``pve.example.com:8006`` → ``(pve.example.com, 8006)``
    - Bare IPv6: ``2001:db8::1`` → ``([2001:db8::1], default_port)``
    - Bracketed IPv6: ``[2001:db8::1]`` → ``([2001:db8::1], default_port)``
    - Bracketed IPv6 with port: ``[2001:db8::1]:8007`` → ``([2001:db8::1], 8007)``
    """
    # Bare IPv6 — multiple colons, no brackets
    if _IPV6_BARE.match(host) and host.count(":") > 1:
        return f"[{host}]", default_port

    # Bracketed IPv6 (with or without port)
    m = _IPV6_BRACKETED.match(host)
    if m:
        addr, port_str = m.group(1), m.group(2)
        return f"[{addr}]", int(port_str) if port_str else default_port

    # host:port (non-IPv6)
    m = _HOST_WITH_PORT.match(host)
    if m:
        return m.group(1), int(m.group(2))

    return host, default_port


def _build_base_url(
    host: str,
    port: int,
    path_prefix: str = "",
) -> str:
    """Build a base HTTPS URL from host components."""
    netloc, resolved_port = _parse_host(host, port)
    netloc = f"{netloc}:{resolved_port}"
    prefix = path_prefix.strip("/")
    path = f"/{prefix}" if prefix else ""
    return f"https://{netloc}{path}"


def _build_ssl_context(verify_ssl: bool, cert: str | None) -> ssl.SSLContext | bool:
    """Build an SSL context from configuration."""
    if not verify_ssl:
        return False
    ctx = ssl.create_default_context()
    if cert:
        # cert may be a CA bundle file or a client cert PEM.
        # Try CA bundle first; if that fails, fall back to client cert chain.
        # Log a warning on fallback so operators notice that custom CA verification
        # is NOT active (server cert will be validated against system CAs instead).
        try:
            ctx.load_verify_locations(cafile=cert)
        except ssl.SSLError:
            logger.warning(
                "cert %r could not be loaded as a CA bundle (ssl.SSLError); "
                "treating it as a client cert chain instead. "
                "Custom CA will NOT be used for server certificate verification — "
                "verification will fall back to system CAs.",
                cert,
            )
            ctx.load_cert_chain(cert)
    return ctx


class HttpsBackend(AbstractBackend):
    """Async HTTPS backend — the primary way to connect to a real Proxmox service.

    Supports:
    - Password auth with automatic ticket renewal and 2FA/TOTP
    - API token auth (stateless)
    - IPv6 host normalization
    - Reverse-proxy path prefix
    - HTTP proxy
    - Configurable SSL/TLS and client certificates
    - File upload (small: in-memory, large: aiohttp streaming multipart)
    - None-value filtering on params and data

    Example::

        backend = HttpsBackend(
            host="pve.example.com",
            service_config=SERVICES["PVE"],
            auth=TicketAuth(username="admin@pam", password="secret", ...),
            verify_ssl=False,
        )
        async with backend:
            nodes = await backend.request("GET", "/api2/json/nodes")
    """

    def __init__(
        self,
        *,
        host: str,
        service_config: ServiceConfig,
        auth: AuthStrategy,
        port: int | None = None,
        path_prefix: str = "",
        verify_ssl: bool = True,
        cert: str | None = None,
        timeout: int = 5,
        connect_timeout: int | None = None,
        proxies: dict[str, str] | None = None,
        max_retries: int = 0,
        retry_backoff: float = 0.5,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        resolved_port = port if port is not None else service_config.default_port
        self._base_url = _build_base_url(host, resolved_port, path_prefix)
        # Cache parsed URL components to avoid re-parsing on every _url_for() call.
        _parsed = urlsplit(self._base_url)
        self._base_scheme = _parsed.scheme
        self._base_netloc = _parsed.netloc
        self._base_path = _parsed.path or "/"
        self._service_config = service_config
        self._auth = auth
        self._ssl = _build_ssl_context(verify_ssl, cert)
        self._timeout = aiohttp.ClientTimeout(total=timeout, connect=connect_timeout)
        _proxies = proxies or {}
        self._proxy = _proxies.get("https") or _proxies.get("http")
        # Guard against negative retry settings: a negative max_retries makes the
        # request loop run zero attempts, leaving last_exc unset and tripping the
        # final assertion instead of raising a meaningful error.
        if max_retries < 0:
            raise ValueError(f"max_retries must be >= 0, got {max_retries}")
        if retry_backoff < 0:
            raise ValueError(f"retry_backoff must be >= 0, got {retry_backoff}")
        self._max_retries = max_retries
        self._retry_backoff = retry_backoff

        self._session: aiohttp.ClientSession | None = session
        self._session_loop: asyncio.AbstractEventLoop | None = None
        # A caller-supplied ("bring your own") session is owned by the caller:
        # it is reused verbatim and never closed by this backend. Its cookie jar
        # may re-quote the Proxmox ticket, which request()/_upload() handle by
        # sending the auth cookie verbatim in an explicit header instead.
        self._session_external: bool = session is not None
        # The ticket endpoint lives under the service API prefix
        # (e.g. /api2/json/access/ticket), same as every other request.
        # Build it via _url_for() so it also respects any reverse-proxy
        # path prefix baked into _base_url. Posting to a bare
        # /access/ticket returns HTTP 500 "no such file" on real Proxmox.
        self._ticket_url = self._url_for(f"{service_config.api_path_prefix}/access/ticket")

    # ------------------------------------------------------------------
    # Context manager support
    # ------------------------------------------------------------------

    async def __aenter__(self) -> HttpsBackend:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    # ------------------------------------------------------------------
    # AbstractBackend interface
    # ------------------------------------------------------------------

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> Any:
        """Execute a request while refusing every HTTP 3xx, including 304."""
        return await self._request(method, path, params=params, data=data)

    async def request_envelope(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> ResponseEnvelope[Any]:
        """Execute a request while preserving response-level attributes."""
        return await self._request(
            method,
            path,
            params=params,
            data=data,
            preserve_envelope=True,
        )

    async def request_bounded(
        self,
        method: str,
        path: str,
        *,
        max_response_bytes: int,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> Any:
        """Execute a request with a pre-materialization response byte limit."""
        if (
            not isinstance(max_response_bytes, int)
            or isinstance(max_response_bytes, bool)
            or max_response_bytes <= 0
        ):
            raise ValueError("max_response_bytes must be a positive integer")
        if method.upper() != "GET" or (data and _has_file(data)):
            raise ValueError("bounded responses support GET requests only")
        return await self._request(
            method,
            path,
            params=params,
            data=data,
            max_response_bytes=max_response_bytes,
        )

    async def request_bounded_envelope(
        self,
        method: str,
        path: str,
        *,
        max_response_bytes: int,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> ResponseEnvelope[Any]:
        """Execute a bounded request while preserving response attributes."""
        if (
            not isinstance(max_response_bytes, int)
            or isinstance(max_response_bytes, bool)
            or max_response_bytes <= 0
        ):
            raise ValueError("max_response_bytes must be a positive integer")
        if method.upper() != "GET" or (data and _has_file(data)):
            raise ValueError("bounded responses support GET requests only")
        return await self._request(
            method,
            path,
            params=params,
            data=data,
            max_response_bytes=max_response_bytes,
            preserve_envelope=True,
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        max_response_bytes: int | None = None,
        preserve_envelope: bool = False,
    ) -> Any:
        """Execute an HTTPS request against the Proxmox API."""
        session = await self._ensure_session()
        await self._ensure_authenticated(session)
        clean_params = (_filter_none(params) or None) if params else None
        clean_data = _filter_none(data) if data else None
        method = method.upper()
        url = self._url_for(path)
        headers, cookies = self._request_auth(session, method)
        if max_response_bytes is not None:
            headers["Accept-Encoding"] = "identity"

        if clean_data and _has_file(clean_data):
            return await self._upload(
                session,
                method,
                url,
                clean_data,
                headers,
                cookies,
                clean_params,
                self._proxy,
            )
        clean_params, json_body = self._request_payload(method, clean_params, clean_data)
        return await self._request_with_retries(
            session,
            method,
            path,
            url,
            headers,
            cookies,
            clean_params,
            json_body,
            max_response_bytes,
            preserve_envelope,
        )

    def _request_auth(
        self, session: aiohttp.ClientSession, method: str
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Build request authentication without allowing cookie re-quoting."""
        headers = {
            "Accept": "application/json",
            **self._auth.build_headers(method),
        }
        cookies = self._auth.build_cookies()
        if self._session_external and cookies:
            # A caller-supplied session's cookie jar auto-stores the auth cookie
            # (PVEAuthCookie) from the ticket POST and re-quotes it on send;
            # Proxmox rejects a *quoted* cookie with 401. We can't change the
            # caller's jar quoting, so drop the auth cookie from the jar and send
            # it verbatim via an explicit Cookie header instead. Verified against
            # a loopback server: a jar-stored cookie otherwise overrides the
            # header, so the purge is required, not just the header.
            self._purge_jar_auth_cookie(session)
            headers["Cookie"] = "; ".join(f"{name}={value}" for name, value in cookies.items())
            cookies = {}
        return headers, cookies

    @staticmethod
    def _request_payload(
        method: str,
        clean_params: dict[str, Any] | None,
        clean_data: dict[str, Any] | None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Place filtered request data in the provider's expected location."""
        json_body = clean_data if method not in ("GET", "DELETE") else None
        if method in ("GET", "DELETE") and clean_data:
            if clean_params:
                clean_params.update(clean_data)
            else:
                clean_params = clean_data
        return clean_params, json_body

    async def _request_with_retries(
        self,
        session: aiohttp.ClientSession,
        method: str,
        path: str,
        url: str,
        headers: dict[str, str],
        cookies: dict[str, str],
        params: dict[str, Any] | None,
        json_body: dict[str, Any] | None,
        max_response_bytes: int | None,
        preserve_envelope: bool,
    ) -> Any:
        """Execute safe-method retries while retaining typed transport errors."""
        is_safe = method in ("GET", "HEAD")
        attempts = self._max_retries + 1 if is_safe else 1
        last_exc: ResourceException | None = None
        request_kwargs = self._request_options(
            method,
            url,
            headers,
            cookies,
            params,
            json_body,
            max_response_bytes,
        )

        for attempt in range(attempts):
            await self._wait_for_retry(attempt)

            try:
                async with session.request(**request_kwargs) as resp:
                    return await self._handle_response(
                        resp,
                        method,
                        path,
                        max_response_bytes=max_response_bytes,
                        preserve_envelope=preserve_envelope,
                    )

            except asyncio.TimeoutError as exc:
                logger.warning("Request timed out: %s %s (attempt %d)", method, path, attempt + 1)
                last_exc = ProxmoxTimeoutError(f"Request timed out: {method} {path}")
                last_exc.__cause__ = exc

            except aiohttp.ClientSSLError as exc:
                # SSL errors are not transient; raise immediately without retry.
                logger.error("SSL error: %s %s — %s", method, path, exc)
                raise ProxmoxConnectionError(f"SSL error connecting to Proxmox API: {exc}") from exc

            except aiohttp.ClientConnectorError as exc:
                logger.warning(
                    "Cannot connect to Proxmox API: %s %s — %s (attempt %d)",
                    method,
                    path,
                    exc,
                    attempt + 1,
                )
                last_exc = ProxmoxConnectionError(f"Cannot connect to Proxmox API: {exc}")
                last_exc.__cause__ = exc

            except aiohttp.ClientError as exc:
                logger.warning(
                    "HTTPS request failed: %s %s — %s (attempt %d)",
                    method,
                    path,
                    exc,
                    attempt + 1,
                )
                last_exc = ProxmoxConnectionError(f"Network error: {exc}")
                last_exc.__cause__ = exc

            except ResourceException as exc:
                if exc.status_code in (502, 503, 504):
                    logger.warning(
                        "Retryable HTTP %d: %s %s (attempt %d)",
                        exc.status_code,
                        method,
                        path,
                        attempt + 1,
                    )
                    last_exc = exc
                else:
                    raise

        assert last_exc is not None
        raise last_exc

    def _request_options(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        cookies: dict[str, str],
        params: dict[str, Any] | None,
        json_body: dict[str, Any] | None,
        max_response_bytes: int | None,
    ) -> dict[str, Any]:
        """Build aiohttp options with redirect following disabled."""
        options: dict[str, Any] = {
            "method": method,
            "url": url,
            "headers": headers,
            "cookies": cookies,
            "params": params,
            "json": json_body,
            "ssl": self._ssl,
            "timeout": self._timeout,
            "proxy": self._proxy,
            "allow_redirects": False,
        }
        if max_response_bytes is not None:
            options["auto_decompress"] = False
        return options

    async def _wait_for_retry(self, attempt: int) -> None:
        """Apply capped exponential backoff after the first attempt."""
        if attempt > 0:
            delay = min(self._retry_backoff * (2 ** (attempt - 1)), 30.0)
            await asyncio.sleep(delay)

    async def close(self) -> None:
        """Close the underlying aiohttp session.

        No-op for a caller-supplied ("bring your own") session: its lifecycle is
        owned by the caller, so the reference is kept and the socket left open.
        """
        if self._session_external:
            return
        if self._session is None or self._session.closed:
            self._session = None
            self._session_loop = None
            return

        current_loop = asyncio.get_running_loop()
        if self._session_loop is None or self._session_loop is current_loop:
            await self._session.close()
        else:
            logger.debug(
                "close() called from different loop than session creation; "
                "scheduling close on original loop"
            )
            # Capture the session in a local: the instance attributes are cleared
            # below (before the scheduled callback runs on the owner loop), so the
            # closure must not read self._session or it would hit None and leak
            # the socket.
            session = self._session
            owner_loop = self._session_loop
            try:
                if owner_loop.is_running():

                    def _schedule_close() -> None:
                        asyncio.create_task(session.close())

                    owner_loop.call_soon_threadsafe(_schedule_close)
            except Exception:
                logger.debug("Failed to schedule session close on original loop", exc_info=True)

        self._session = None
        self._session_loop = None

    # ------------------------------------------------------------------
    # Token access
    # ------------------------------------------------------------------

    async def get_tokens(self) -> tuple[str, str]:
        """Return (ticket, csrf_token) for the HTTPS ticket-auth backend.

        Raises:
            RuntimeError: If token auth is used (no ticket exists).
        """
        from proxmox_sdk.sdk.auth.ticket import TicketAuth

        if not isinstance(self._auth, TicketAuth):
            raise RuntimeError("get_tokens() is only available with password/ticket auth")
        if not self._auth.is_authenticated:
            session = await self._ensure_session()
            await self._ensure_authenticated(session)
        return self._auth.get_auth_tokens()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _purge_jar_auth_cookie(self, session: aiohttp.ClientSession) -> None:
        """Remove the Proxmox auth cookie from a session's cookie jar.

        A caller-supplied session auto-stores the auth cookie (e.g.
        ``PVEAuthCookie``) from the ticket POST and re-quotes it on send, which
        Proxmox rejects with 401. Dropping it from the jar lets the verbatim
        ``Cookie`` header set in :meth:`request` take effect instead.
        """
        cookie_name = self._service_config.auth_cookie_name
        try:
            session.cookie_jar.clear(lambda cookie: cookie.key == cookie_name)
        except TypeError:
            # Older aiohttp without predicate support on clear(): fall back to a
            # full clear (the backend does not rely on any other jar cookies).
            session.cookie_jar.clear()

    async def _ensure_session(self) -> aiohttp.ClientSession:
        # A caller-supplied session is used verbatim: never rebuilt or closed.
        if self._session_external and self._session is not None:
            return self._session

        current_loop = asyncio.get_running_loop()

        if (
            self._session is not None
            and not self._session.closed
            and self._session_loop is not None
            and self._session_loop is not current_loop
        ):
            logger.warning(
                "Detected aiohttp session loop mismatch; rebuilding session on current loop"
            )
            old_session = self._session
            old_loop = self._session_loop
            self._session = None
            self._session_loop = None

            # Attempt best-effort cleanup on the loop that owns the old session.
            try:
                if old_loop.is_running():

                    def _schedule_close() -> None:
                        asyncio.create_task(old_session.close())

                    old_loop.call_soon_threadsafe(_schedule_close)
            except Exception:
                logger.debug("Failed to schedule stale aiohttp session close", exc_info=True)

        if self._session is None or self._session.closed:
            connector = aiohttp.TCPConnector()
            self._session = aiohttp.ClientSession(
                connector=connector,
                timeout=self._timeout,
                # Proxmox rejects a *quoted* PVEAuthCookie. aiohttp quotes cookie
                # values containing special chars (: @ = / +) by default, which
                # mangles the ticket and 401s every authenticated request.
                # quote_cookie=False sends the value verbatim — and it applies to
                # the per-request cookies= path the backend uses, not just the jar.
                cookie_jar=aiohttp.CookieJar(quote_cookie=False),
            )
            self._session_loop = current_loop
        return self._session

    async def _ensure_authenticated(self, session: aiohttp.ClientSession) -> None:
        if isinstance(self._auth, EnsurableAuthStrategy):
            await self._auth.ensure_ready(
                session, self._ticket_url, ssl=self._ssl, proxy=self._proxy
            )

    def _url_for(self, path: str) -> str:
        """Build full URL from a path, respecting path prefix."""
        # Avoid double-prefixing: if path already starts with base_url, return it
        if path.startswith("http://") or path.startswith("https://"):
            return path
        joined_path = posixpath.join(self._base_path, path.lstrip("/"))
        return urlunsplit((self._base_scheme, self._base_netloc, joined_path, "", ""))

    async def _handle_response(
        self,
        resp: aiohttp.ClientResponse,
        method: str,
        path: str,
        *,
        max_response_bytes: int | None = None,
        preserve_envelope: bool = False,
    ) -> Any:
        """Reject every 3xx before reading, then parse and unwrap the response."""
        if 300 <= resp.status < 400:
            raise ProxmoxRedirectError(resp.status, resp.headers.get("Location"))

        raw = await HttpsBackend._response_json(self, resp, max_response_bytes)
        HttpsBackend._raise_for_status(resp, raw)
        if preserve_envelope:
            return ResponseEnvelope.from_raw(raw)
        if isinstance(raw, dict) and "data" in raw:
            return raw["data"]
        return raw

    async def _response_json(
        self,
        resp: aiohttp.ClientResponse,
        max_response_bytes: int | None,
    ) -> Any:
        """Parse an ordinary or bounded response body as JSON."""
        if max_response_bytes is None:
            try:
                return await resp.json(content_type=None)
            except Exception:
                return {"data": await resp.text()}
        return await HttpsBackend._read_bounded_json(self, resp, max_response_bytes)

    @staticmethod
    def _raise_for_status(resp: aiohttp.ClientResponse, raw: Any) -> None:
        """Raise the established typed error for a failed HTTP response."""
        if resp.status < 400:
            return
        errors = cast(dict[str, Any] | None, raw.get("errors")) if isinstance(raw, dict) else None
        content = raw.get("data", "") if isinstance(raw, dict) else str(raw)
        raise ResourceException(
            status_code=resp.status,
            status_message=resp.reason or "",
            content=str(content),
            errors=errors,
        )

    async def _read_bounded_json(
        self, resp: aiohttp.ClientResponse, max_response_bytes: int
    ) -> Any:
        """Read and decode JSON without buffering more than the caller's limit."""
        content_encoding = resp.headers.get("content-encoding", "identity").lower()
        if content_encoding not in {"", "identity"}:
            raise UnsupportedResponseEncodingError()
        if resp.content_length is not None and resp.content_length > max_response_bytes:
            raise ResponseTooLargeError(max_response_bytes)
        body = bytearray()
        async for chunk in resp.content.iter_chunked(min(65_536, max_response_bytes + 1)):
            if len(body) + len(chunk) > max_response_bytes:
                raise ResponseTooLargeError(max_response_bytes)
            body.extend(chunk)
        try:
            return json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {"data": body.decode(errors="replace")}

    async def _upload(
        self,
        session: aiohttp.ClientSession,
        method: str,
        url: str,
        data: dict[str, Any],
        headers: dict[str, str],
        cookies: dict[str, str],
        params: dict[str, Any] | None,
        proxy: str | None,
    ) -> Any:
        """Handle multipart file uploads using aiohttp FormData."""
        form = aiohttp.FormData()
        for key, value in data.items():
            if isinstance(value, io.IOBase):
                filename = getattr(value, "name", key)
                if hasattr(filename, "split"):
                    import os

                    filename = os.path.basename(filename)
                form.add_field(key, value, filename=filename)
            else:
                form.add_field(key, str(value))

        # Remove Content-Type so aiohttp sets multipart boundary
        upload_headers = {k: v for k, v in headers.items() if k.lower() != "content-type"}

        try:
            async with session.request(
                method=method,
                url=url,
                headers=upload_headers,
                cookies=cookies,
                data=form,
                params=params,
                ssl=self._ssl,
                timeout=aiohttp.ClientTimeout(total=3600),  # uploads can be slow
                proxy=proxy,
                allow_redirects=False,
            ) as resp:
                return await self._handle_response(resp, method, url)

        except aiohttp.ClientError as exc:
            raise ResourceException(
                status_code=503,
                status_message="Service Unavailable",
                content=f"File upload failed: {exc}",
            ) from exc

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_config(
        cls,
        config: ProxmoxConfig,
        service_config: ServiceConfig,
    ) -> HttpsBackend:
        """Build an HttpsBackend from a ProxmoxConfig dataclass."""
        from proxmox_sdk.sdk.auth.ticket import TicketAuth
        from proxmox_sdk.sdk.auth.token import TokenAuth, parse_token_id

        if config.token_id and config.token_secret:
            user, token_name = parse_token_id(config.token_id)
            auth: TicketAuth | TokenAuth = TokenAuth(
                user=user,
                token_name=token_name,
                token_value=config.token_secret,
                service_config=service_config,
            )
        else:
            auth = TicketAuth(
                username=config.username or "",
                password=config.password or "",
                service_config=service_config,
                otp=getattr(config, "otp", None),
                otptype=getattr(config, "otptype", "totp"),
            )

        # Extract host from api_url
        parsed = urlsplit(str(config.api_url))
        host = parsed.netloc or parsed.path

        return cls(
            host=host,
            service_config=service_config,
            auth=auth,
            verify_ssl=config.verify_ssl,
            cert=getattr(config, "cert", None),
            timeout=getattr(config, "timeout", 5),
            connect_timeout=getattr(config, "connect_timeout", None),
            proxies=getattr(config, "proxies", None),
            path_prefix=getattr(config, "path_prefix", ""),
            max_retries=getattr(config, "max_retries", 0),
            retry_backoff=getattr(config, "retry_backoff", 0.5),
        )


def _has_file(data: dict[str, Any]) -> bool:
    """True if any value in the dict is a file-like object."""
    return any(isinstance(v, io.IOBase) for v in data.values())


__all__ = ["HttpsBackend", "STREAMING_SIZE_THRESHOLD"]
