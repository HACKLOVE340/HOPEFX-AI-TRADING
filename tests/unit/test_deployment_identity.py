# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Static checks for immutable deployment identity.

These tests deliberately inspect the files that can select production code. A
workflow-run deployment must carry the completed CI run's head SHA through SSH;
Argo and legacy Kubernetes manifests must not silently select ``main`` or
``latest``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
REVISION = "bced13408e9ccbbe9982187f0329fe7cd37f52b7"  # pragma: allowlist secret — the reviewed commit id, published in the manifest it pins
_SHA = re.compile(r"^[0-9a-f]{40}$")


def test_vps_workflow_deploys_the_completed_run_head_sha() -> None:
    text = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
    spec = yaml.safe_load(text)
    triggers = spec.get("on", spec.get(True, {})) or {}

    assert "workflow_run" in triggers
    assert "github.event.workflow_run.head_sha" in text
    # The variable was renamed DEPLOY_SHA → DEPLOY_COMMIT when the deploy job gained the
    # evidence verifier. What matters is unchanged: one commit variable, carried from the
    # completed run, fetched and checked out by that exact identity.
    assert "envs: DEPLOY_COMMIT," in text or "envs: DEPLOY_COMMIT" in text
    assert 'git fetch --no-tags origin "$DEPLOY_COMMIT"' in text
    assert 'git reset --hard "$DEPLOY_COMMIT"' in text
    assert "git reset --hard origin/main" not in text
    assert "github.event.workflow_run.head_branch" not in text or "origin/main" not in text


def test_manual_vps_deploy_requires_an_explicit_sha() -> None:
    text = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
    spec = yaml.safe_load(text)
    triggers = spec.get("on", spec.get(True, {})) or {}
    inputs = triggers["workflow_dispatch"]["inputs"]

    # `deploy_sha` was only ever declared while the guard tested `verified_commit`, so the
    # manual path could not run at all. It now declares the complete evidence tuple and the
    # commit input is required — a stronger contract than the single SHA this test used to
    # name, because the deploy must name the run and artifact the evidence came from.
    assert inputs["verified_commit"]["required"] is True
    assert inputs["verified_commit"]["type"] == "string"
    for evidence_input in ("verified_run_id", "verified_artifact_id", "verified_artifact_digest"):
        assert inputs[evidence_input]["required"] is True, f"{evidence_input} must be required"
    assert "DEPLOY_COMMIT must be a 40-character lowercase commit SHA" in text


def test_deployment_script_refuses_a_checkout_identity_mismatch() -> None:
    text = (ROOT / "deployments/deploy.sh").read_text(encoding="utf-8")
    assert "git rev-parse HEAD" in text
    assert "does not match DEPLOY_SHA" in text
    assert "origin/main" not in text


def test_argocd_source_and_chart_image_are_pinned_to_the_reviewed_revision() -> None:
    path = ROOT / "k8s/argocd-app.yaml"
    text = path.read_text(encoding="utf-8")
    spec = yaml.safe_load(text)
    revision = spec["spec"]["source"]["targetRevision"]
    parameters = spec["spec"]["source"]["helm"]["parameters"]
    image_tag = next(item["value"] for item in parameters if item["name"] == "image.tag")

    assert _SHA.fullmatch(revision)
    assert revision == REVISION
    # The chart's image identity is a release-digest placeholder, not a stale literal tag:
    # `.github/workflows/release.yml` renders it with the digest it just pushed and then
    # asserts no placeholder survives (`! grep -R '${HOPEFX_RELEASE_DIGEST}'`), so the
    # published manifest is digest-bound to the image built in that run. A literal revision
    # in a tag would name a commit, not the image, and would rot.
    assert image_tag in (REVISION, "${HOPEFX_RELEASE_DIGEST}")
    assert ":latest" not in text
    assert "targetRevision: main" not in text
    assert 'value: "latest"' not in text


@pytest.mark.parametrize(
    "path",
    [
        ROOT / "k8s/k8s-deployment.yaml",
        ROOT / "deployments/k8s/deployment.yaml",
    ],
)
def test_legacy_kubernetes_manifests_do_not_use_latest(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert ":latest" not in text
    images = re.findall(r"^\s*image:\s*(\S+)", text, flags=re.MULTILINE)
    assert images, f"no image reference measured in {path}"
    app_images = [image for image in images if "redis" not in image]
    assert app_images

    def _immutable(image: str) -> bool:
        # Either a literal sha256 digest, or the explicit placeholder that release.yml renders
        # and then proves gone. What may never appear is a mutable selector (`:latest`, `:main`)
        # or a bare tag, which would let the cluster choose code nobody reviewed.
        if image.endswith("@sha256:${HOPEFX_RELEASE_DIGEST}"):
            return True
        return bool(re.search(r"@sha256:[0-9a-f]{64}$", image))

    assert all(_immutable(image) for image in app_images), f"not digest-bound: {app_images}"
    assert all(image.rsplit(":", 1)[-1] != "latest" for image in app_images)


def test_helm_workloads_fail_closed_without_an_explicit_registry_digest() -> None:
    values = yaml.safe_load((ROOT / "helm/hopefx/values.yaml").read_text(encoding="utf-8"))
    image = values["image"]
    assert _SHA.fullmatch(image["tag"])
    assert image["tag"] == REVISION
    # The chart must not invent or silently select a registry digest.
    assert image["digest"] == ""

    for name in ("deployment.yaml", "deployment-trading.yaml"):
        text = (ROOT / "helm/hopefx/templates" / name).read_text(encoding="utf-8")
        assert "required" in text
        assert ".Values.image.digest" in text
        assert "real registry digest" in text
        assert "if .Values.image.digest" not in text
        assert ":{{ .Values.image.tag }}" not in text
        assert ":latest" not in text


def test_helm_values_document_the_operator_digest_override() -> None:
    text = (ROOT / "helm/hopefx/values.yaml").read_text(encoding="utf-8")
    assert "--set image.digest=sha256:..." in text
    assert "operator-verified digest" in text
