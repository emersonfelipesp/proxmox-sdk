"""Exercise the native event checkout with closed local Git transport fixtures."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".gitea/workflows/ci.yml"
SOURCE_URL = "https://git.nmulti.cloud/emersonfelipesp/proxmox-sdk.git"
UV_ARCHIVE_URL = (
    "https://releases.astral.sh/github/uv/releases/download/"
    "${UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz"
)
UV_ARCHIVE_SHA256 = "e490a6464492183c5d4534a5527fb4440f7f2bb2f228162ad7e4afe076dc0224"
JOBS = ("static", "syntax", "schema-tests", "docs-package")


def _checkout(job: str = "static") -> dict[str, Any]:
    workflow = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
    return workflow["jobs"][job]["steps"][0]


def _git(directory: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments],
        cwd=directory,
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    return result.stdout.strip()


@pytest.fixture
def source_repository(tmp_path: Path) -> tuple[Path, str, str]:
    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "--initial-branch=main")
    (source / ".gitignore").write_text(".tmp/\n")
    for value in ("parent", "event"):
        (source / "payload.txt").write_text(value)
        _git(source, "add", "payload.txt", ".gitignore")
        _git(
            source,
            "-c",
            "user.name=Checkout Fixture",
            "-c",
            "user.email=checkout@example.invalid",
            "commit",
            "-m",
            value,
        )
    head = _git(source, "rev-parse", "HEAD")
    parent = _git(source, "rev-parse", "HEAD^")
    _git(source, "update-ref", "refs/pull/7/head", head)
    return source, parent, head


def _run_checkout(
    workspace: Path,
    source: Path,
    sha: str,
    ref: str = "refs/heads/main",
    job: str = "static",
) -> subprocess.CompletedProcess[str]:
    workspace.mkdir(exist_ok=True)
    # Only the closed fixture redirects the fixed production URL to a local repository.
    # No workflow input, global configuration, hook, or production source is changed.
    environment = {
        **os.environ,
        "GITHUB_WORKSPACE": str(workspace),
        "SOURCE_SHA": sha,
        "SOURCE_REF": ref,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "/bin/false",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{source.as_uri()}.insteadOf",
        "GIT_CONFIG_VALUE_0": SOURCE_URL,
    }
    return subprocess.run(
        ["bash", "-c", _checkout(job)["run"]],
        cwd=workspace,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )


@pytest.mark.parametrize("job", JOBS)
def test_checkout_is_first_and_binds_the_event_without_remote_actions(job: str) -> None:
    step = _checkout(job)
    assert step["name"] == "Checkout exact event source"
    assert "uses" not in step
    assert step["env"] == {
        "SOURCE_SHA": "${{ github.event.pull_request.head.sha || github.sha }}",
        "SOURCE_REF": "${{ github.ref }}",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "/bin/false",
    }
    assert f"git remote add origin {SOURCE_URL}" in step["run"]
    assert "credential.helper= -c http.extraHeader= fetch" in step["run"]


@pytest.mark.parametrize("job", JOBS)
@pytest.mark.parametrize("ref", ["refs/heads/main", "refs/pull/7/head"])
def test_checkout_retains_exact_detached_source_and_complete_ref_history(
    tmp_path: Path,
    source_repository: tuple[Path, str, str],
    job: str,
    ref: str,
) -> None:
    source, parent, head = source_repository
    workspace = tmp_path / "workspace"
    result = _run_checkout(workspace, source, head, ref, job)
    assert result.returncode == 0, result.stderr
    assert _git(workspace, "rev-parse", "HEAD") == head
    assert _git(workspace, "log", "--format=%H").splitlines() == [head, parent]
    assert _git(workspace, "rev-parse", "--is-shallow-repository") == "false"
    assert _git(workspace, "config", "--local", "--get", "remote.origin.url") == SOURCE_URL
    assert (workspace / ".git/HEAD").read_text().strip() == head


def test_moved_event_ref_fails_before_any_source_is_checked_out(
    tmp_path: Path, source_repository: tuple[Path, str, str]
) -> None:
    source, parent, _head = source_repository
    workspace = tmp_path / "workspace"
    result = _run_checkout(workspace, source, parent)
    assert result.returncode != 0
    assert not (workspace / "payload.txt").exists()


@pytest.mark.parametrize(
    "sha,ref",
    [
        ("", "refs/heads/main"),
        ("--help", "refs/heads/main"),
        ("0" * 40, "--upload-pack=unexpected"),
        ("0" * 40, "refs/heads/invalid:ref"),
    ],
)
def test_invalid_event_identity_is_refused_before_repository_initialization(
    tmp_path: Path, source_repository: tuple[Path, str, str], sha: str, ref: str
) -> None:
    source, _parent, _head = source_repository
    workspace = tmp_path / "workspace"
    result = _run_checkout(workspace, source, sha, ref)
    assert result.returncode != 0
    assert not (workspace / ".git").exists()


def test_missing_remote_ref_is_an_explicit_transport_failure_without_fallback(
    tmp_path: Path, source_repository: tuple[Path, str, str]
) -> None:
    source, _parent, head = source_repository
    workspace = tmp_path / "workspace"
    result = _run_checkout(workspace, source, head, "refs/heads/missing")
    assert result.returncode != 0
    assert "couldn't find remote ref" in result.stderr
    assert not (workspace / "payload.txt").exists()


def test_preexisting_repository_is_preserved_and_refused(
    tmp_path: Path, source_repository: tuple[Path, str, str]
) -> None:
    source, _parent, head = source_repository
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _git(workspace, "init")
    marker = workspace / "caller-owned.txt"
    marker.write_text("preserve")
    result = _run_checkout(workspace, source, head)
    assert result.returncode != 0
    assert marker.read_text() == "preserve"
    assert not (workspace / "payload.txt").exists()


def _bootstrap(job: str = "static") -> dict[str, Any]:
    workflow = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
    return workflow["jobs"][job]["steps"][1]


@pytest.mark.parametrize("job", JOBS)
def test_bootstrap_pins_uv_and_installs_exact_cpython(job: str) -> None:
    bootstrap = _bootstrap(job)
    script = bootstrap["run"]
    assert bootstrap["name"] == "Bootstrap pinned uv and CPython 3.14.7"
    assert bootstrap["env"] == {
        "UV_ARCHIVE_SHA256": UV_ARCHIVE_SHA256,
        "UV_VERSION": "0.11.28",
    }
    assert {"if", "continue-on-error", "uses"}.isdisjoint(bootstrap)
    expected_fragments = (
        UV_ARCHIVE_URL,
        "sha256sum --check --strict -",
        '"uv 0.11.28"|"uv 0.11.28 "*)',
        'UV_PYTHON_DOWNLOADS=manual "$tool_dir/uv" python install --no-bin --python-downloads-json-url "$manifest" 3.14.7',
        "sys.version_info[:3] == (3, 14, 7)",
        'platform.python_implementation() == "CPython"',
        "UV_PYTHON_DOWNLOADS=never",
    )
    for fragment in expected_fragments:
        assert fragment in script
    assert "/python/cpython-" not in script
