"""Structural release and Kubernetes image provenance hardening tests."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / ".github" / "workflows" / "release.yml"
MANIFEST_ROOTS = (ROOT / "k8s", ROOT / "deployments" / "k8s")
WORKLOAD_KINDS = {"Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob"}
SEMVER_TAG = re.compile(r"^v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
DIGEST_REF = re.compile(r"^.+@sha256:[0-9a-f]{64}$")
DIGEST_TEMPLATE_REF = re.compile(r"^.+@sha256:\$\{HOPEFX_RELEASE_DIGEST\}$")
RELEASE_IMAGE_REPOSITORIES = {
    "hopefx/ai-trading",
    "ghcr.io/hacklove340/hopefx-api",
}


def _manifest_images(text: str) -> list[str]:
    """Extract images only from workload containers, not comments/examples."""
    images: list[str] = []
    for document in yaml.safe_load_all(text):
        if not isinstance(document, dict) or document.get("kind") not in WORKLOAD_KINDS:
            continue
        pod_spec = document.get("spec", {}).get("template", {}).get("spec", {})
        for field in ("initContainers", "containers", "ephemeralContainers"):
            for container in pod_spec.get(field, []) or []:
                if isinstance(container, dict) and isinstance(container.get("image"), str):
                    images.append(container["image"])
    return images


def _assert_production_images_are_immutable_or_versioned(text: str) -> None:
    images = _manifest_images(text)
    assert images, "image scan found no workload containers"
    for image in images:
        assert ":latest" not in image, f"mutable latest image reference: {image}"
        if "@sha256:" in image:
            assert DIGEST_REF.fullmatch(image) or DIGEST_TEMPLATE_REF.fullmatch(image), (
                f"malformed image digest reference/template: {image}"
            )
            continue
        repository, separator, tag = image.rpartition(":")
        if repository in RELEASE_IMAGE_REPOSITORIES:
            raise AssertionError(f"release image must use the verified digest template, not a tag: {image}")
        assert separator and repository and SEMVER_TAG.fullmatch(tag), (
            f"non-digest production images must use an explicit semantic release tag: {image}"
        )


def _assert_release_images_share_digest_template(text: str) -> None:
    images = _manifest_images(text)
    release_images = [image for image in images if image.split("@", 1)[0] in RELEASE_IMAGE_REPOSITORIES]
    assert len(release_images) == 1 and DIGEST_TEMPLATE_REF.fullmatch(release_images[0]), (
        f"Kubernetes release image is not bound to one digest template: {release_images}"
    )


def _assert_argocd_image_uses_digest_template(text: str) -> None:
    # The Helm chart renders image.repository@image.digest (fail-closed on the
    # digest), so ArgoCD must set those two parameters, not image.tag.
    assert "name: image.repository" in text
    assert 'value: "hopefx/ai-trading"' in text
    assert "name: image.digest" in text
    assert 'value: "sha256:${HOPEFX_RELEASE_DIGEST}"' in text
    assert 'value: "latest"' not in text


def _assert_release_supply_chain_contract(text: str) -> None:
    required = (
        "id: build",
        "steps.build.outputs.digest",
        "docker buildx imagetools inspect",
        "PUSHED_DIGEST",
        "sha256:",
        "command -v docker",
        "command -v jq",
        "exit 127",
        "Login to GHCR",
        "packages: write",
        "ghcr.io/hacklove340/hopefx-api:${{ steps.get_version.outputs.VERSION }}",
        "for image in hopefx/ai-trading ghcr.io/hacklove340/hopefx-api",
        "release-image-manifests",
        "HOPEFX_RELEASE_DIGEST",
        "k8s/argocd-app.yaml",
    )
    for marker in required:
        assert marker in text, f"release provenance control missing: {marker}"
    assert re.search(r"(?m)^\s{10}provenance: mode=max\s*$", text), (
        "release provenance control missing: provenance: mode=max"
    )
    assert re.search(r"(?m)^\s{10}sbom: true\s*$", text), "release provenance control missing: sbom: true"
    assert 'select(.annotations["vnd.docker.reference.type"] == "attestation-manifest")' in text, (
        "release provenance control missing: attestation-manifest"
    )
    # Publishing both the compatibility tag and the release tag remains a
    # feature; production manifests are forbidden from consuming the former.
    assert "hopefx/ai-trading:${{ steps.get_version.outputs.VERSION }}" in text
    assert "hopefx/ai-trading:latest" in text
    assert "ghcr.io/hacklove340/hopefx-api:latest" in text


def test_all_production_workload_images_avoid_mutable_latest() -> None:
    for root in MANIFEST_ROOTS:
        for path in sorted(root.rglob("*.y*ml")):
            text = path.read_text(encoding="utf-8")
            if _manifest_images(text):
                _assert_production_images_are_immutable_or_versioned(text)


def test_kubernetes_release_images_share_one_digest_template() -> None:
    release_images: list[str] = []
    for root in MANIFEST_ROOTS:
        for path in sorted(root.rglob("*.y*ml")):
            text = path.read_text(encoding="utf-8")
            if path.name == "argocd-app.yaml":
                _assert_argocd_image_uses_digest_template(text)
                continue
            if any(repository in text for repository in RELEASE_IMAGE_REPOSITORIES):
                _assert_release_images_share_digest_template(text)
                release_images.extend(
                    image for image in _manifest_images(text) if image.split("@", 1)[0] in RELEASE_IMAGE_REPOSITORIES
                )
    assert set(release_images) == {
        "ghcr.io/hacklove340/hopefx-api@sha256:${HOPEFX_RELEASE_DIGEST}",
        "hopefx/ai-trading@sha256:${HOPEFX_RELEASE_DIGEST}",
    }


def test_mutable_latest_injected_into_a_manifest_is_rejected() -> None:
    path = ROOT / "k8s" / "k8s-deployment.yaml"
    text = path.read_text(encoding="utf-8")
    mutated = text.replace("@sha256:${HOPEFX_RELEASE_DIGEST}", ":latest", 1)
    assert mutated != text, "negative-test mutation did not apply"
    with pytest.raises(AssertionError, match="latest"):
        _assert_production_images_are_immutable_or_versioned(mutated)


def test_release_image_tag_injected_into_a_manifest_is_rejected() -> None:
    path = ROOT / "deployments" / "k8s" / "deployment.yaml"
    text = path.read_text(encoding="utf-8")
    mutated = text.replace("@sha256:${HOPEFX_RELEASE_DIGEST}", ":11.0.0", 1)
    assert mutated != text, "negative-test mutation did not apply"
    with pytest.raises(AssertionError, match="verified digest template"):
        _assert_production_images_are_immutable_or_versioned(mutated)


def test_registry_digest_divergence_is_rejected() -> None:
    path = ROOT / "k8s" / "k8s-deployment.yaml"
    text = path.read_text(encoding="utf-8")
    mutated = text.replace("@sha256:${HOPEFX_RELEASE_DIGEST}", "@sha256:" + "deadbeef" * 8, 1)
    assert mutated != text, "negative-test mutation did not apply"
    with pytest.raises(AssertionError, match="one digest template"):
        _assert_release_images_share_digest_template(mutated)


def test_argocd_latest_override_injected_into_a_manifest_is_rejected() -> None:
    path = ROOT / "k8s" / "argocd-app.yaml"
    text = path.read_text(encoding="utf-8")
    mutated = text.replace('value: "sha256:${HOPEFX_RELEASE_DIGEST}"', 'value: "latest"', 1)
    assert mutated != text, "negative-test mutation did not apply"
    with pytest.raises(AssertionError, match="value"):
        _assert_argocd_image_uses_digest_template(mutated)


def test_unversioned_mutable_dependency_tag_is_rejected() -> None:
    path = ROOT / "k8s" / "redis-cluster.yaml"
    text = path.read_text(encoding="utf-8")
    mutated = text.replace("redis:7.4.2-alpine", "redis:7-alpine", 1)
    assert mutated != text, "negative-test mutation did not apply"
    with pytest.raises(AssertionError, match="semantic release tag"):
        _assert_production_images_are_immutable_or_versioned(mutated)


def test_release_workflow_requires_digest_and_attestation_checks() -> None:
    _assert_release_supply_chain_contract(RELEASE.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("marker", "replacement"),
    (
        ("          provenance: mode=max", ""),
        ("          sbom: true", ""),
        (
            'select(.annotations["vnd.docker.reference.type"] == "attestation-manifest")',
            'select(.annotations["vnd.docker.reference.type"] == "image-manifest")',
        ),
    ),
)
def test_release_gate_fails_when_a_supply_chain_control_is_removed(marker: str, replacement: str) -> None:
    text = RELEASE.read_text(encoding="utf-8")
    mutated = text.replace(marker, replacement, 1)
    assert mutated != text, f"negative-test mutation did not apply: {marker}"
    with pytest.raises(AssertionError, match="release provenance control missing"):
        _assert_release_supply_chain_contract(mutated)
