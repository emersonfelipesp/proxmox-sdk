"""Semantic contracts for release workflows and the container supply chain."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
GITHUB_WORKFLOWS = ROOT / ".github" / "workflows"
GITEA_WORKFLOWS = ROOT / ".gitea" / "workflows"
FULL_SHA_ACTION = re.compile(r"^[^\s@]+@[0-9a-f]{40}$")


def test_python_support_floor_is_consistent() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["requires-python"] == ">=3.13"
    assert project["tool"]["ruff"]["target-version"] == "py313"
    assert project["tool"]["pyright"]["pythonVersion"] == "3.13"

    workflow_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in [*GITHUB_WORKFLOWS.glob("*.yml"), *GITEA_WORKFLOWS.glob("*.yml")]
    )
    assert not re.search(r'python-version:\s*["\[]?3\.(?:10|11|12)(?:[.\]",]|$)', workflow_text)
    assert 'python-version: "3.13.14"' in workflow_text


def _workflow(path: Path) -> dict[str, Any]:
    value = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert isinstance(value, dict)
    return value


def _github(name: str) -> dict[str, Any]:
    return _workflow(GITHUB_WORKFLOWS / name)


def _gitea(name: str) -> dict[str, Any]:
    return _workflow(GITEA_WORKFLOWS / name)


def _uses(job: dict[str, Any]) -> list[str]:
    return [step["uses"] for step in job.get("steps", []) if "uses" in step]


def test_release_triggers_and_manual_modes_are_fail_closed() -> None:
    release = _github("publish-testpypi.yml")
    assert release["on"]["push"]["tags"] == ["v*rc*"]
    assert release["on"]["release"]["types"] == ["published"]
    assert release["concurrency"]["cancel-in-progress"] == "false"

    docker = _github("docker-hub-publish.yml")
    assert set(docker["on"]["workflow_dispatch"]["inputs"]) == {"source_ref"}
    context_text = str(docker["jobs"]["resolve-publish-source"]["steps"])
    assert "Manual Docker runs cannot publish" in context_text
    assert "full lowercase commit SHA" in context_text
    assert "Reusable publishers must build the exact triggering event SHA" in context_text


def test_final_release_docker_verifier_dispatch_is_fail_closed() -> None:
    workflow = _github("release-docker-verify.yml")
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    job = workflow["jobs"]["release-context"]

    assert set(inputs) == {"release_tag"}
    assert inputs["release_tag"]["required"] == "true"
    assert "github.ref == 'refs/heads/main'" in job["if"]
    assert job["outputs"]["source_sha"] == "${{ steps.release.outputs.source_sha }}"


def test_final_release_docker_verifier_binds_existing_release_identity() -> None:
    job = _github("release-docker-verify.yml")["jobs"]["release-context"]
    _source_index, source = _step(
        job["steps"], "Resolve trusted source without caller-supplied SHA"
    )
    _checkout_index, checkout = _step(job["steps"], "Checkout released source")
    _release_index, release = _step(job["steps"], "Confirm final GitHub Release context")

    assert checkout["with"]["ref"] == "${{ steps.source.outputs.source_sha }}"
    assert "repos/$REPOSITORY/commits/$RELEASE_TAG" in source["run"]
    assert 'test "$target_sha" = "$source_sha"' in source["run"]
    assert '(.draft | type) == "boolean"' in source["run"]
    assert '(.prerelease | type) == "boolean"' in source["run"]
    assert "test \"$release_state\" = 'false:false'" in source["run"]
    assert 'test "$release_tag" = "v${VERSION}"' in release["run"]
    assert 'test "$target_sha" = "$SOURCE_SHA"' in release["run"]
    assert 'test "$tag_sha" = "$SOURCE_SHA"' in release["run"]


def test_final_release_docker_verifier_is_read_only() -> None:
    text = (GITHUB_WORKFLOWS / "release-docker-verify.yml").read_text(encoding="utf-8")

    assert "jq -er '.prerelease'" not in text
    for forbidden in (
        "docker login",
        "docker push",
        "docker buildx imagetools create",
        "gh release create",
        "twine upload",
        "pypa/gh-action-pypi-publish",
        "packages: write",
    ):
        assert forbidden not in text


def test_credentialed_jobs_are_protected_and_artifact_only() -> None:
    jobs: list[tuple[dict[str, Any], str, str]] = [
        (_github("publish-testpypi.yml"), "publish-testpypi", "testpypi"),
        (_github("publish-testpypi.yml"), "publish-pypi", "pypi"),
        (
            _github("publish-testpypi.yml"),
            "stage-service-images",
            "dockerhub-candidate",
        ),
        (
            _github("publish-testpypi.yml"),
            "promote-all-docker-images",
            "dockerhub-release",
        ),
        (_github("docker-hub-publish.yml"), "stage-images", "dockerhub-candidate"),
        (
            _github("docker-hub-publish.yml"),
            "promote-development",
            "dockerhub-development",
        ),
    ]
    for workflow, job_name, environment in jobs:
        job = workflow["jobs"][job_name]
        assert job["environment"] == environment
        assert not any(action.startswith("actions/checkout@") for action in _uses(job))

    release_text = (GITHUB_WORKFLOWS / "publish-testpypi.yml").read_text(encoding="utf-8")
    assert "TEST_PYPI_USERNAME" not in release_text
    assert "PYPI_USERNAME" not in release_text
    assert "pypa/gh-action-pypi-publish@ed0c53931b1dc9bd32cbe73a98c7f6766f8a527e" in (release_text)
    assert "secrets: inherit" not in release_text
    assert "secrets: inherit" not in (GITHUB_WORKFLOWS / "ci.yml").read_text(encoding="utf-8")


def test_public_source_mirroring_is_unconditionally_held() -> None:
    mirror = _gitea("mirror-github.yml")
    assert set(mirror["on"]) == {"workflow_dispatch"}
    assert not mirror["on"]["workflow_dispatch"]
    mirror_job = mirror["jobs"]["mirror"]
    assert mirror_job["if"] == "${{ false }}"
    assert "env" not in mirror_job
    assert mirror_job["steps"] == [
        {
            "name": "Follow the verified package-first operator procedure",
            "run": 'echo "Public promotion is held. Follow docs/release-evidence.md."',
        }
    ]
    mirror_text = (GITEA_WORKFLOWS / "mirror-github.yml").read_text(encoding="utf-8")
    assert "secrets." not in mirror_text
    assert "git push" not in mirror_text


def test_actionlint_exception_is_limited_to_the_intentional_mirror_hold() -> None:
    config = _workflow(ROOT / ".github" / "actionlint.yaml")
    assert config == {
        "paths": {
            ".gitea/workflows/mirror-github.yml": {
                "ignore": [r'^constant expression "false" in condition\. remove the if: section$']
            }
        }
    }


def test_distribution_build_is_reproducible_and_serialized() -> None:
    release_text = (GITHUB_WORKFLOWS / "publish-testpypi.yml").read_text(encoding="utf-8")
    gitea_text = (GITEA_WORKFLOWS / "publish-package.yml").read_text(encoding="utf-8")
    for text in (release_text, gitea_text):
        assert "SOURCE_DATE_EPOCH" in text
        assert "build_reproducible_distributions.py" in text
        assert "distribution-manifest.json" in text
    assert "cancel-in-progress: false" in release_text


def test_public_promotion_waits_for_served_pypi_bytes_and_all_candidates() -> None:
    release = _github("publish-testpypi.yml")
    jobs = release["jobs"]
    assert jobs["publish-docker"]["needs"] == ["prepare-release", "verify-pypi-artifacts"]
    assert jobs["publish-docker"]["with"]["mode"] == "stage"
    assert jobs["build-service-images"]["needs"] == [
        "prepare-release",
        "verify-pypi-artifacts",
    ]
    promotion_needs = set(jobs["promote-all-docker-images"]["needs"])
    assert promotion_needs == {
        "prepare-release",
        "verify-pypi-artifacts",
        "publish-docker",
        "stage-service-images",
        "smoke-service-candidates",
    }
    assert "docker buildx imagetools create" in str(jobs["promote-all-docker-images"]["steps"])
    assert "Validate candidate provenance fan-in" in str(jobs["promote-all-docker-images"]["steps"])
    assert jobs["promote-all-docker-images"]["concurrency"] == {
        "group": "proxmox-sdk-stable-docker-promotion",
        "cancel-in-progress": "false",
    }
    assert "releases/latest" in str(jobs["promote-all-docker-images"]["steps"])

    docker = _github("docker-hub-publish.yml")
    assert docker["on"]["workflow_call"]["outputs"]["raw_digest"]
    assert "candidate-" in str(docker["jobs"]["stage-images"]["steps"])
    assert docker["jobs"]["promote-development"]["needs"] == [
        "resolve-publish-source",
        "stage-images",
        "smoke-candidates",
    ]


def test_repository_publication_hashes_served_bytes_and_binds_project_wheel() -> None:
    release_text = (GITHUB_WORKFLOWS / "publish-testpypi.yml").read_text(encoding="utf-8")
    assert "--skip-existing" not in release_text
    assert '--download-dir "$RUNNER_TEMP/proxmox-sdk-pypi"' in release_text
    assert "pypi-wheel-${{ needs.prepare-release.outputs.version }}" in release_text
    assert "PROXMOX_SDK_WHEEL_SHA256=" in release_text
    assert "PROXMOX_SDK_WHEEL=" in release_text
    assert "Wait for PyPI package" not in release_text
    assert "pip install --dry-run" not in release_text

    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY dist/ /tmp/proxmox-sdk-dist/" in dockerfile
    assert "printf '%s  %s\\n' \"${PROXMOX_SDK_WHEEL_SHA256}\"" in dockerfile
    assert '"/tmp/proxmox-sdk-dist/${PROXMOX_SDK_WHEEL}"' in dockerfile
    assert "sha256sum -c -" in dockerfile
    assert "sha256sum --check" not in dockerfile
    assert '"proxmox-sdk==${PROXMOX_SDK_VERSION}"' not in dockerfile


def test_gitea_package_workflow_topology_and_runner_lanes() -> None:
    gitea = _gitea("publish-package.yml")
    assert gitea["on"]["push"]["tags"] == ["v*"]
    assert set(gitea["jobs"]) == {"prepare-package", "verify-and-seal", "publish-candidate"}
    prepare = gitea["jobs"]["prepare-package"]
    verify = gitea["jobs"]["verify-and-seal"]
    publish = gitea["jobs"]["publish-candidate"]
    assert prepare["runs-on"] == "ci-untrusted-python312"
    assert verify["runs-on"] == "release-builder"
    assert publish["runs-on"] == "release-publisher"
    assert not str(verify["runs-on"]).startswith("ci-untrusted-")
    assert not str(publish["runs-on"]).startswith("ci-untrusted-")
    assert verify["needs"] == "prepare-package"
    assert publish["needs"] == "verify-and-seal"
    assert gitea["permissions"] == {"contents": "read", "packages": "none"}


def test_gitea_package_workflow_has_no_alternate_credential_path() -> None:
    gitea_text = (GITEA_WORKFLOWS / "publish-package.yml").read_text(encoding="utf-8")
    secret_names = set(re.findall(r"secrets\.([A-Z0-9_]+)", gitea_text))
    assert secret_names == {"PACKAGE_WRITE_TOKEN"}
    for forbidden in (
        "TWINE_USERNAME",
        "TWINE_PASSWORD",
        "GITEA_PACKAGE_TOKEN",
        "packages: write",
        "pypa/gh-action-pypi-publish",
        "twine upload",
    ):
        assert forbidden not in gitea_text
    assert "actions/setup-python@" not in gitea_text
    assert "jq --arg" not in gitea_text
    assert "actions/upload-artifact@c6a3b2bd78b3985e4b2f15397fec357f0fd808de" in gitea_text


def test_gitea_package_metadata_is_identity_bound() -> None:
    gitea = _gitea("publish-package.yml")
    prepare = gitea["jobs"]["prepare-package"]
    gitea_text = (GITEA_WORKFLOWS / "publish-package.yml").read_text(encoding="utf-8")
    assert "Prerelease publication is restricted to rc versions" in gitea_text
    assert "local or development segments" in gitea_text
    assert "github.server_url" in gitea_text
    assert "https://git.nmulti.cloud" in gitea_text
    assert 'python-version: "3.13.14"' in gitea_text
    assert "uv run --locked python - <<'PY'" in gitea_text
    meta = next(
        step for step in prepare["steps"] if step.get("name") == "Validate tag and package metadata"
    )
    assert meta["env"]["RELEASE_RUN_ID"] == "${{ github.run_id }}"
    assert meta["env"]["RELEASE_RUN_ATTEMPT"] == "${{ github.run_attempt }}"
    assert 're.fullmatch(r"[1-9][0-9]*", run_id)' in meta["run"]
    assert 're.fullmatch(r"[1-9][0-9]*", run_attempt)' in meta["run"]


def test_gitea_package_attestation_is_identity_bound() -> None:
    prepare = _gitea("publish-package.yml")["jobs"]["prepare-package"]
    gitea_text = (GITEA_WORKFLOWS / "publish-package.yml").read_text(encoding="utf-8")
    upload = next(
        step for step in prepare["steps"] if step.get("name") == "Upload attested package candidate"
    )
    assert upload["with"]["name"] == "${{ steps.meta.outputs.artifact_name }}"
    assert upload["with"]["path"] == "release-artifacts/proxmox-sdk-gitea-candidate.tar"
    assert "PROXMOX_SDK_CANDIDATE_SHA256=" in gitea_text
    assert 'workflow_path=".gitea/workflows/publish-package.yml"' in gitea_text
    assert "workflow_sha256=sha256" in gitea_text


def test_gitea_package_manifest_and_provenance_remain_separate() -> None:
    gitea_text = (GITEA_WORKFLOWS / "publish-package.yml").read_text(encoding="utf-8")
    assert 'provenance_path = pathlib.Path("release-artifacts/gitea-provenance.json")' in gitea_text
    assert "distribution_manifest_sha256=distribution_manifest_sha256" in gitea_text
    assert "manifest.update(\n              source_sha=" in gitea_text


def test_gitea_seal_digest_is_exported_and_checked_before_publication() -> None:
    jobs = _gitea("publish-package.yml")["jobs"]
    verify = jobs["verify-and-seal"]
    publish = jobs["publish-candidate"]
    assert verify["outputs"]["seal_sha256"] == "${{ steps.seal.outputs.seal_sha256 }}"
    assert verify["outputs"]["source_date_epoch"] == (
        "${{ needs.prepare-package.outputs.source_date_epoch }}"
    )
    assert "verify-actions" in str(verify["steps"])
    assert "harden-actions-seal" in str(publish["steps"])
    assert "publish-actions" in str(publish["steps"])
    assert str(publish["steps"]).count("--seal-sha256") == 2
    assert '--server-url "https://git.nmulti.cloud"' in str(publish["steps"])
    assert "PACKAGE_WRITE_TOKEN is required for Gitea package publication" in str(publish["steps"])
    evidence = publish["steps"][-1]
    assert evidence["name"] == "Upload source-bound publication evidence"
    assert evidence["with"]["retention-days"] == "90"
    assert (
        "${{ github.sha }}-${{ github.run_id }}-${{ github.run_attempt }}"
        in evidence["with"]["name"]
    )


def test_gitea_host_compatibility_units_keep_credentials_separate() -> None:
    verifier_unit = (ROOT / "tools" / "proxmox-sdk-gitea-verify@.service").read_text(
        encoding="utf-8"
    )
    publisher_unit = (ROOT / "tools" / "proxmox-sdk-gitea-publisher@.service").read_text(
        encoding="utf-8"
    )

    assert "registry.json" not in verifier_unit
    assert "gitea-read.json" not in publisher_unit
    assert "policy.json" not in publisher_unit
    assert "gitea_package_publisher.py verify" in verifier_unit
    assert "gitea_package_publisher.py seal" in verifier_unit
    assert "gitea_package_publisher.py publish" in publisher_unit
    assert "/opt/proxmox-sdk-publisher/bin/nms" in (
        ROOT / "tools" / "gitea_package_publisher.py"
    ).read_text(encoding="utf-8")
    for unit in (verifier_unit, publisher_unit):
        assert "uv " not in unit
        assert "pip " not in unit
        assert "twine" not in unit.lower()


def test_gitea_record_remains_an_rc_gate_for_public_release() -> None:
    release_text = (GITHUB_WORKFLOWS / "publish-testpypi.yml").read_text(encoding="utf-8")
    assert 'tags: ["v*rc*"]' in release_text
    assert "The tag trigger is restricted to PEP 440 rc versions" in release_text
    assert "needs.prepare-release.outputs.is_final == 'true'" in release_text


def _replace_last(text: str, old: str, new: str) -> str:
    before, separator, after = text.rpartition(old)
    assert separator
    return before + new + after


def _move_named_step_after(text: str, moving_name: str, target_name: str) -> str:
    workflow = yaml.load(text, Loader=yaml.BaseLoader)
    steps = workflow["jobs"]["publish-candidate"]["steps"]
    moving = next(step for step in steps if step.get("name") == moving_name)
    steps.remove(moving)
    target_index = next(
        index for index, step in enumerate(steps) if step.get("name") == target_name
    )
    steps.insert(target_index + 1, moving)
    return yaml.safe_dump(workflow, sort_keys=False)


def _named_step(job: dict[str, Any], name: str) -> dict[str, Any]:
    matches = [step for step in job["steps"] if step.get("name") == name]
    assert len(matches) == 1
    return matches[0]


def _assert_gitea_release_runner_contract(jobs: dict[str, Any]) -> None:
    verify = jobs["verify-and-seal"]
    publish = jobs["publish-candidate"]
    assert verify["runs-on"] == "release-builder"
    assert publish["runs-on"] == "release-publisher"
    assert not str(verify["runs-on"]).startswith("ci-untrusted-")
    assert not str(publish["runs-on"]).startswith("ci-untrusted-")


def _assert_gitea_publish_source_fetch_contract(publish: dict[str, Any]) -> None:
    assert not any(action.startswith("actions/checkout@") for action in _uses(publish))
    source_fetch = _named_step(
        publish, "Fetch exact tag source anonymously for independent rebuild"
    )
    assert source_fetch["env"] == {
        "EVENT_SOURCE_SHA": "${{ github.sha }}",
        "EVENT_TAG": "${{ github.ref_name }}",
        "TOOL_ROOT": (
            "${{ runner.temp }}/proxmox-sdk-publisher-source-"
            "${{ github.run_id }}-${{ github.run_attempt }}"
        ),
    }
    run = source_fetch["run"]
    assert 'git init "$TOOL_ROOT"' in run
    assert (
        'git -C "$TOOL_ROOT" remote add origin \\\n'
        "  https://git.nmulti.cloud/emersonfelipesp/proxmox-sdk.git" in run
    )
    assert run.count("https://git.nmulti.cloud/emersonfelipesp/proxmox-sdk.git") == 1
    assert 'git -C "$TOOL_ROOT" fetch --force --no-tags --depth 1 origin' in run
    assert '"+refs/tags/${EVENT_TAG}:refs/tags/${EVENT_TAG}"' in run
    assert 'git -C "$TOOL_ROOT" checkout --detach "$EVENT_SOURCE_SHA"' in run
    assert 'test "$(git -C "$TOOL_ROOT" rev-parse HEAD)" = "$EVENT_SOURCE_SHA"' in run
    assert (
        'test "$(git -C "$TOOL_ROOT" rev-parse '
        '"refs/tags/${EVENT_TAG}^{commit}")" = "$EVENT_SOURCE_SHA"' in run
    )
    for forbidden in (
        "github.server_url",
        "github.token",
        "GITHUB_TOKEN",
        "GIT_ASKPASS",
        "secrets.",
    ):
        assert forbidden not in str(source_fetch)


def _assert_gitea_rebuild_contract(
    publish: dict[str, Any], credentialed_step: dict[str, Any]
) -> None:
    source_fetch = _named_step(
        publish, "Fetch exact tag source anonymously for independent rebuild"
    )
    locked_tools = _named_step(publish, "Prepare isolated locked publisher tool")
    rebuild = _named_step(publish, "Independently rebuild and compare exact tag distributions")
    _assert_gitea_publish_source_fetch_contract(publish)
    assert publish["steps"].index(source_fetch) < publish["steps"].index(rebuild)
    assert publish["steps"].index(locked_tools) < publish["steps"].index(rebuild)
    assert publish["steps"].index(rebuild) < publish["steps"].index(credentialed_step)
    assert 'uv lock --directory "$TOOL_ROOT" --check' in locked_tools["run"]
    assert '--directory "$TOOL_ROOT" --locked --extra test --group dev' in locked_tools["run"]
    assert "build_reproducible_distributions.py" in rebuild["run"]
    assert "filecmp.cmp" in rebuild["run"]
    assert "show -s --format=%ct HEAD)" in rebuild["run"]
    assert rebuild["env"]["SOURCE_DATE_EPOCH"] == (
        "${{ needs.verify-and-seal.outputs.source_date_epoch }}"
    )
    assert "secrets.PACKAGE_WRITE_TOKEN" not in str(rebuild)


def test_gitea_publish_source_fetch_rejects_token_bearing_checkout_mutation() -> None:
    publish = _gitea("publish-package.yml")["jobs"]["publish-candidate"]
    _assert_gitea_publish_source_fetch_contract(publish)
    publish["steps"].insert(
        0,
        {
            "name": "Mutated token-bearing checkout",
            "uses": "actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd",
            "with": {
                "ref": "${{ github.sha }}",
                "token": "${{ secrets.PACKAGE_WRITE_TOKEN }}",
            },
        },
    )

    with pytest.raises(AssertionError):
        _assert_gitea_publish_source_fetch_contract(publish)


def _assert_gitea_publisher_security_contract(text: str) -> None:
    workflow = yaml.load(text, Loader=yaml.BaseLoader)
    assert isinstance(workflow, dict)
    jobs = workflow["jobs"]
    publish = jobs["publish-candidate"]
    _assert_gitea_release_runner_contract(jobs)
    secret_steps = [step for step in publish["steps"] if "secrets.PACKAGE_WRITE_TOKEN" in str(step)]
    assert len(secret_steps) == 1
    assert secret_steps[0]["name"] == "Publish sealed package and verify served bytes"
    _assert_gitea_rebuild_contract(publish, secret_steps[0])
    publish_run = secret_steps[0]["run"]
    assert '--server-url "https://git.nmulti.cloud"' in publish_run
    assert "github.server_url" not in publish_run
    assert str(publish["steps"]).count("--seal-sha256") == 2


@pytest.mark.parametrize(
    "mutate",
    [
        lambda text: text.replace("runs-on: release-builder", "runs-on: ci-untrusted-python312"),
        lambda text: text.replace("runs-on: release-publisher", "runs-on: ci-untrusted-python312"),
        lambda text: _move_named_step_after(
            text,
            "Independently rebuild and compare exact tag distributions",
            "Publish sealed package and verify served bytes",
        ),
        lambda text: text.replace("filecmp.cmp", "files_are_equal", 1),
        lambda text: _replace_last(
            text,
            '--server-url "https://git.nmulti.cloud"',
            '--server-url "${{ github.server_url }}"',
        ),
        lambda text: text.replace(
            "          EVENT_SOURCE_SHA: ${{ github.sha }}",
            "          EVENT_SOURCE_SHA: ${{ github.sha }}\n"
            "          EARLY_TOKEN: ${{ secrets.PACKAGE_WRITE_TOKEN }}",
            1,
        ),
        lambda text: text.replace('            --seal-sha256 "$EXPECTED_SEAL_SHA256" \\\n', "", 1),
    ],
)
def test_gitea_publisher_security_mutations_are_detected(
    mutate: Any,
) -> None:
    text = (GITEA_WORKFLOWS / "publish-package.yml").read_text(encoding="utf-8")

    with pytest.raises(AssertionError):
        _assert_gitea_publisher_security_contract(mutate(text))


def _assert_reconciler_revalidates_seal(text: str) -> None:
    start = text.index("def reconcile_actions_publication(")
    end = text.index("\ndef publish_verified_candidate(", start)
    assert text[start:end].count("revalidate_seal()") == 2


def test_removed_reconciler_revalidation_mutation_is_detected() -> None:
    text = (ROOT / "tools" / "gitea_package_publisher.py").read_text(encoding="utf-8")
    start = text.index("def reconcile_actions_publication(")
    mutated = text[:start] + text[start:].replace("    revalidate_seal()\n", "", 1)

    with pytest.raises(AssertionError):
        _assert_reconciler_revalidates_seal(mutated)


def test_gitea_candidate_uses_canonical_public_server_provenance() -> None:
    prepare = _gitea("publish-package.yml")["jobs"]["prepare-package"]
    metadata = next(
        step for step in prepare["steps"] if step.get("name") == "Validate tag and package metadata"
    )
    attestation = next(
        step
        for step in prepare["steps"]
        if step.get("name") == "Bind attestation to the workflow run and candidate bytes"
    )

    assert "RELEASE_SERVER_URL" not in metadata["env"]
    assert attestation["env"]["CANONICAL_SERVER_URL"] == "https://git.nmulti.cloud"
    assert 'server_url=os.environ["CANONICAL_SERVER_URL"]' in attestation["run"]
    assert "${{ github.server_url }}" not in str(prepare["steps"])


def test_gitea_package_secret_is_scoped_only_to_the_publish_step() -> None:
    workflow = _gitea("publish-package.yml")
    publish_steps = workflow["jobs"]["publish-candidate"]["steps"]
    credentialed = [step for step in publish_steps if "secrets.PACKAGE_WRITE_TOKEN" in str(step)]
    assert len(credentialed) == 1
    publish = credentialed[0]
    assert publish["name"] == "Publish sealed package and verify served bytes"
    assert publish["timeout-minutes"] == "5"
    assert publish["env"]["PACKAGE_WRITE_TOKEN"] == "${{ secrets.PACKAGE_WRITE_TOKEN }}"
    later = publish_steps[publish_steps.index(publish) + 1 :]
    assert all("PACKAGE_WRITE_TOKEN" not in str(step.get("env", {})) for step in later)

    for job_name, job in workflow["jobs"].items():
        for step in job["steps"]:
            references = re.findall(r"secrets\.([A-Z0-9_]+)", str(step))
            if job_name == "publish-candidate" and step is publish:
                assert references == ["PACKAGE_WRITE_TOKEN"]
            else:
                assert references == []


def test_no_other_gitea_workflow_or_runner_receives_package_credentials() -> None:
    forbidden = (
        "TWINE_PASSWORD",
        "TWINE_USERNAME",
        "GITEA_PACKAGE_TOKEN",
        "GITEA_PACKAGE_USERNAME",
        ".pypirc",
        "packages: write",
    )
    for path in GITEA_WORKFLOWS.glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        for value in forbidden:
            assert value not in text, f"{value!r} must not appear in {path.name}"
        if path.name != "publish-package.yml":
            assert "release-publisher" not in text
            assert "secrets.PACKAGE_WRITE_TOKEN" not in text


def test_current_python_base_and_direct_apk_inputs_are_pinned() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    reviewed = (
        "python:3.13.14-alpine3.24@"
        "sha256:399babc8b49529dabfd9c922f2b5eea81d611e4512e3ed250d75bd2e7683f4b0"
    )
    assert dockerfile.count(reviewed) == 3
    for package in (
        "build-base=0.5-r4",
        "curl=8.23.0-r0",
        "nginx=1.30.8-r1",
        "supervisor=4.3.0-r1",
        "ca-certificates=20261020-r0",
        "nss-tools=3.133-r0",
        "openssl=3.5.10-r0",
    ):
        assert package in dockerfile
    all_workflow_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in [*GITHUB_WORKFLOWS.glob("*.yml"), *GITEA_WORKFLOWS.glob("*.yml")]
    )
    assert "3.13.3" not in all_workflow_text
    assert 'python-version: "3.13.14"' in all_workflow_text


def test_container_helper_images_and_artifacts_are_identity_bound() -> None:
    paths = (
        GITHUB_WORKFLOWS / "docker-hub-publish.yml",
        GITHUB_WORKFLOWS / "publish-testpypi.yml",
        GITHUB_WORKFLOWS / "release-docker-verify.yml",
    )
    text = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    assert (
        "docker.io/tonistiigi/binfmt@"
        "sha256:400a4873b838d1b89194d982c45e5fb3cda4593fbfd7e08a02e76b03b21166f0"
    ) in text
    assert (
        "docker.io/moby/buildkit:buildx-stable-1@"
        "sha256:2f5adac4ecd194d9f8c10b7b5d7bceb5186853db1b26e5abd3a657af0b7e26ec"
    ) in text
    assert "tonistiigi/binfmt:latest" not in text
    assert "image_id" in text
    assert "archive_sha256" in text
    assert "sbom_sha256" in text
    assert "registry_manifest_digest" in text
    assert "io.nmulti.proxmox-sdk.wheel.sha256" in text
    assert "overwrite: true" in text
    assert (
        "dist-${{ steps.meta.outputs.source_sha }}-${{ github.run_id }}-${{ github.run_attempt }}"
    ) in text
    assert "CANDIDATE_RUN_TOKEN: ${{ github.run_id }}-${{ github.run_attempt }}" in text
    assert 'test "$arch_digest" = "$pushed_digest"' in text
    assert ".run_id == $run_id and .run_attempt == $run_attempt" in text


def test_both_architectures_and_all_services_receive_runtime_smoke_tests() -> None:
    docker = _github("docker-hub-publish.yml")
    assert docker["jobs"]["build-image"]["strategy"]["matrix"]["arch"] == [
        "amd64",
        "arm64",
    ]
    assert docker["jobs"]["smoke-candidates"]["strategy"]["matrix"]["variant"] == [
        "raw",
        "nginx",
        "granian",
    ]
    assert "generate_container_sbom.py" in str(docker["jobs"]["build-image"]["steps"])

    release = _github("publish-testpypi.yml")
    service_matrix = release["jobs"]["build-service-images"]["strategy"]["matrix"]
    assert service_matrix["service"] == ["all", "pve", "pbs", "pdm"]
    assert service_matrix["arch"] == ["amd64", "arm64"]

    post = _github("release-docker-verify.yml")
    post_matrix = post["jobs"]["verify-image"]["strategy"]["matrix"]
    assert post_matrix["identity"] == ["raw", "nginx", "granian", "all", "pve", "pbs", "pdm"]
    assert post_matrix["arch"] == ["amd64", "arm64"]


def test_network_calls_and_tests_have_explicit_bounds() -> None:
    verifier = (ROOT / "tests" / "verify_repository_artifacts.py").read_text(encoding="utf-8")
    assert "--request-timeout" in verifier
    assert "--download-timeout" in verifier
    assert "--max-artifact-bytes" in verifier
    assert "total download deadline" in verifier

    post_text = (GITHUB_WORKFLOWS / "release-docker-verify.yml").read_text(encoding="utf-8")
    assert "timeout 30s gh api" in post_text
    assert "timeout 120s docker pull" in post_text

    missing: list[str] = []
    paths = [*GITHUB_WORKFLOWS.glob("*.yml"), GITEA_WORKFLOWS / "ci.yml"]
    for path in sorted(paths):
        workflow = _workflow(path)
        for job_name, job in workflow["jobs"].items():
            if "runs-on" in job and "timeout-minutes" not in job:
                missing.append(f"{path.name}:{job_name}")
    assert missing == []


def test_release_evidence_is_a_hard_publication_gate() -> None:
    release = _github("publish-testpypi.yml")
    prepare_steps = str(release["jobs"]["prepare-release"]["steps"])
    assert "verify_release_evidence.py" in prepare_steps
    assert "Validate final public release and package-record evidence" in prepare_steps
    assert "--distribution-manifest" in prepare_steps
    template = (ROOT / ".github" / "RELEASE_EVIDENCE_TEMPLATE.md").read_text(encoding="utf-8")
    assert "Package-of-record manifest SHA256: `<sha256>`" in template
    for item in ("REQ", "ARCH", "IMPL", "STATIC", "TEST", "COVERAGE", "DEFECTS", "OPS"):
        assert f"**{item}**" in template


def test_third_party_actions_are_pinned_to_full_commit_shas() -> None:
    unpinned: list[str] = []
    paths = [
        *GITHUB_WORKFLOWS.glob("*.yml"),
        GITEA_WORKFLOWS / "ci.yml",
        GITEA_WORKFLOWS / "publish-package.yml",
    ]
    for path in sorted(paths):
        workflow = _workflow(path)
        for job_name, job in workflow["jobs"].items():
            for action in _uses(job):
                if not action.startswith("./") and not FULL_SHA_ACTION.fullmatch(action):
                    unpinned.append(f"{path.name}:{job_name}:{action}")
    assert unpinned == []


def test_ci_lints_github_and_gitea_workflows() -> None:
    ci_text = (GITHUB_WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert ".github/workflows/*.yml" in ci_text
    assert ".gitea/workflows/*.yml" in ci_text


def test_permissions_are_read_only_and_tag_terminology_is_truthful() -> None:
    for name in (
        "ci.yml",
        "docker-hub-publish.yml",
        "publish-testpypi.yml",
        "release-docker-verify.yml",
    ):
        assert _github(name)["permissions"] == {"contents": "read"}
    assert _gitea("ci.yml")["permissions"] == {"contents": "read"}
    assert _gitea("publish-package.yml")["permissions"] == {
        "contents": "read",
        "packages": "none",
    }
    assert _gitea("mirror-github.yml")["permissions"] == {"contents": "read"}

    schema = _github("schema-update.yml")
    assert schema["permissions"] == {"contents": "read"}
    assert schema["jobs"]["open-pr"]["permissions"] == {
        "contents": "write",
        "pull-requests": "write",
    }

    checked_paths = [
        ROOT / "README.md",
        ROOT / "docs" / "development.md",
        ROOT / "AGENTS.md",
        ROOT / ".github" / "AGENTS.md",
    ]
    text = "\n".join(path.read_text(encoding="utf-8") for path in checked_paths)
    assert "immutable SHA tag" not in text
    assert "commit traceability tag" in text


def _step(steps: list[dict[str, Any]], name: str) -> tuple[int, dict[str, Any]]:
    for index, step in enumerate(steps):
        if step.get("name") == name:
            return index, step
    raise AssertionError(f"missing workflow step {name!r}")


def test_gitea_package_candidate_prepares_the_same_private_chromium_as_ci() -> None:
    """The candidate build runs the real-browser regressions like pull-request CI.

    Without the job-private runtime the cached headless shell cannot load its
    system libraries and every candidate build fails.
    """
    prep_name = "Prepare job-private Chromium and authenticated Debian libraries"
    ci_steps = _gitea("ci.yml")["jobs"]["schema-tests"]["steps"]
    steps = _gitea("publish-package.yml")["jobs"]["prepare-package"]["steps"]
    _ci_index, ci_prep = _step(ci_steps, prep_name)
    prep_index, prep = _step(steps, prep_name)
    suite_index, suite = _step(steps, "Run static analysis and complete regression suite")
    build_index, _build = _step(steps, "Build twice and require byte-for-byte reproducibility")

    assert prep["run"] == ci_prep["run"]
    assert "if" not in prep and "continue-on-error" not in prep
    assert prep_index < suite_index < build_index
    assert suite["env"] == {
        "FONTCONFIG_FILE": "${{ env.PROXMOX_CHROMIUM_RUNTIME }}/fontconfig/fonts.conf",
        "FONTCONFIG_PATH": "${{ env.PROXMOX_CHROMIUM_RUNTIME }}/fontconfig",
    }
    # The browser library path must not leak into the reproducible build steps.
    assert (
        "printf 'LD_LIBRARY_PATH=\\nPLAYWRIGHT_BROWSERS_PATH=\\n' >> \"$GITHUB_ENV\""
        in suite["run"]
    )
    assert suite["run"].index("pytest -n 4") < suite["run"].index("LD_LIBRARY_PATH=\\n")
