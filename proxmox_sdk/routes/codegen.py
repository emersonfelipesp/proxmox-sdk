"""Routes for codegen endpoints."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from proxmox_sdk.proxmox_codegen.pipeline import (
    LATEST_VERSION_TAG,
    generate_proxmox_codegen_bundle_async,
)
from proxmox_sdk.proxmox_codegen.security import (
    SSRFProtectionError,
    validate_source_url,
    validate_version_tag,
)
from proxmox_sdk.rate_limit import limiter

audit_logger = logging.getLogger("audit")
security = HTTPBearer(auto_error=False)


def verify_codegen_auth(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
) -> None:
    """Verify that the request is authorized to perform codegen operations."""
    api_key = os.environ.get("CODEGEN_API_KEY")
    if not api_key:
        audit_logger.warning("Unauthorized access attempt to /codegen: CODEGEN_API_KEY not set")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CODEGEN_API_KEY environment variable must be set to use codegen endpoints",
        )

    if not credentials or credentials.credentials != api_key:
        audit_logger.warning("Failed authentication attempt to /codegen")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key for codegen operations",
        )


router = APIRouter(dependencies=[Depends(verify_codegen_auth)])


@router.post("/generate")
@limiter.limit("1/hour")
async def generate_viewer_codegen_artifacts(
    request: Request,
    persist: Annotated[
        bool, Query(description="Persist generated artifacts under proxmox_sdk/generated/proxmox.")
    ] = True,
    workers: Annotated[
        int, Query(ge=1, le=32, description="Async worker count for parallel endpoint capture.")
    ] = 10,
    retry_count: Annotated[
        int,
        Query(
            ge=0,
            le=10,
            description="Retry attempts per endpoint for transient Playwright failures.",
        ),
    ] = 2,
    retry_backoff: Annotated[
        float,
        Query(ge=0.0, le=5.0, description="Base exponential backoff seconds between retries."),
    ] = 0.35,
    checkpoint_every: Annotated[
        int,
        Query(
            ge=1, le=500, description="Write crawl checkpoint after this many processed endpoints."
        ),
    ] = 50,
    source_url: Annotated[
        str, Query(description="Proxmox API viewer URL to crawl.")
    ] = "https://pve.proxmox.com/pve-docs/apidoc.html",
    version_tag: Annotated[
        str, Query(description="Version tag used for generated artifacts subdirectory.")
    ] = LATEST_VERSION_TAG,
) -> dict[str, object]:
    """Run Proxmox API Viewer to OpenAPI and Pydantic generation pipeline."""
    audit_logger.info(
        "codegen_request",
        extra={
            "client_ip": request.client.host if request.client else "unknown",
            "source_url": source_url,
            "version_tag": version_tag,
            "workers": workers,
        },
    )
    try:
        source_url = validate_source_url(source_url)
        version_tag = validate_version_tag(version_tag)
    except SSRFProtectionError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    output_dir = None
    if persist:
        output_dir = Path(__file__).resolve().parents[2] / "generated" / "proxmox"

    bundle = await generate_proxmox_codegen_bundle_async(
        output_dir=output_dir,
        source_url=source_url,
        version_tag=version_tag,
        worker_count=workers,
        retry_count=retry_count,
        retry_backoff_seconds=retry_backoff,
        checkpoint_every=checkpoint_every,
    )

    viewer_capture = bundle.capture.get("viewer", {})
    completeness = bundle.capture.get("completeness", {})

    return {
        "message": "Generation completed",
        "source_url": bundle.source_url,
        "version_tag": bundle.version_tag,
        "generated_at": bundle.generated_at,
        "endpoint_count": bundle.endpoint_count,
        "operation_count": bundle.operation_count,
        "viewer": {
            "endpoint_count": viewer_capture.get("endpoint_count"),
            "navigation_items": viewer_capture.get("discovered_navigation_items"),
            "method_count": viewer_capture.get("method_count"),
            "duration_seconds": viewer_capture.get("duration_seconds"),
            "worker_count": viewer_capture.get("worker_count"),
            "failed_endpoint_count": viewer_capture.get("failed_endpoint_count"),
        },
        "completeness": {
            "fallback_method_count": completeness.get("fallback_method_count"),
            "missing_from_viewer": len(completeness.get("missing_from_viewer", [])),
        },
        "output_dir": str(Path(output_dir) / bundle.version_tag) if output_dir else None,
        "retry": {
            "retry_count": retry_count,
            "retry_backoff": retry_backoff,
            "checkpoint_every": checkpoint_every,
        },
    }


@router.get("/openapi")
@limiter.limit("5/hour")
async def proxmox_viewer_openapi(
    request: Request,
    regenerate: Annotated[
        bool, Query(description="Regenerate from upstream viewer before returning OpenAPI output.")
    ] = False,
    workers: Annotated[
        int,
        Query(ge=1, le=32, description="Async worker count used when regeneration is requested."),
    ] = 10,
    version_tag: Annotated[
        str, Query(description="Generated artifact version tag to load.")
    ] = LATEST_VERSION_TAG,
) -> dict[str, object]:
    """Return generated OpenAPI schema for Proxmox API viewer endpoints."""
    from proxmox_sdk.schema import load_proxmox_generated_openapi

    if regenerate:
        output_dir = Path(__file__).resolve().parents[2] / "generated" / "proxmox"
        bundle = await generate_proxmox_codegen_bundle_async(
            output_dir=output_dir,
            version_tag=version_tag,
            worker_count=workers,
        )
        return bundle.openapi

    schema = load_proxmox_generated_openapi(version_tag=version_tag)
    if schema:
        return schema

    return {
        "error": "Schema not found",
        "message": f"Run /codegen/generate first to generate version '{version_tag}'",
    }


@router.get("/pydantic", response_class=PlainTextResponse)
@limiter.limit("5/hour")
async def proxmox_viewer_pydantic_models(
    request: Request,
    regenerate: Annotated[
        bool, Query(description="Regenerate from upstream viewer before returning model source.")
    ] = False,
    version_tag: Annotated[
        str, Query(description="Generated artifact version tag to load.")
    ] = LATEST_VERSION_TAG,
) -> str:
    """Return generated Pydantic v2 models source code for Proxmox API endpoints."""
    from proxmox_sdk.schema import load_pydantic_models

    try:
        version_tag = validate_version_tag(version_tag)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    if regenerate:
        output_dir = Path(__file__).resolve().parents[2] / "generated" / "proxmox"
        bundle = await generate_proxmox_codegen_bundle_async(
            output_dir=output_dir,
            version_tag=version_tag,
        )
        return bundle.pydantic_models_code

    models = load_pydantic_models(version_tag=version_tag)
    if models:
        return models

    return f"# Pydantic models for version {version_tag} not found. Run /codegen/generate first."


@router.get("/versions")
async def list_available_versions() -> dict[str, object]:
    """List available Proxmox OpenAPI versions."""
    from proxmox_sdk.schema import available_proxmox_sdk_versions

    versions = available_proxmox_sdk_versions()
    return {
        "versions": versions,
        "latest": LATEST_VERSION_TAG,
    }


__all__ = ["router"]
