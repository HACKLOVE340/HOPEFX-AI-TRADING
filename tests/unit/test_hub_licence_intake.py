"""Hugging Face Hub licence/gated metadata feeds the discovery queue (HF plan item 15).

The Hub's licence field is the uploader's CLAIM; intake records it as such and
may only shape ``suggested`` -- never ``classification``.
"""

from __future__ import annotations

import pytest

from ai.discovery import Classification, DiscoveryQueue, Kind
from ai.discovery.hub_intake import LicenceVerdict, classify_hub_licence, hub_licence, intake_hub_metadata

TITLES = [("domain-28", "RAG and Information Retrieval")]


def _meta(**kw):
    base = {
        "id": "BAAI/bge-small-en-v1.5",
        "sha": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",  # pragma: allowlist secret
        "gated": False,
        "cardData": {"license": "mit"},
        "tags": ["license:mit", "sentence-transformers"],
        "pipeline_tag": "feature-extraction",
    }
    base.update(kw)
    return base


@pytest.mark.parametrize("lic", ["apache-2.0", "mit", "bsd-3-clause", "bsd-2-clause", "cc-by-4.0", "MIT"])
def test_permissive_licences_are_allowed(lic):
    assert classify_hub_licence(lic, gated=False) is LicenceVerdict.PERMISSIVE


@pytest.mark.parametrize("lic", ["cc-by-nc-4.0", "cc-by-nc-sa-4.0", "cc-by-nc-nd-4.0", "cc-by-sa-4.0"])
def test_cc_prefix_never_admits_non_commercial_or_share_alike(lic):
    assert classify_hub_licence(lic, gated=False) is not LicenceVerdict.PERMISSIVE


def test_non_commercial_is_flagged_as_such():
    assert classify_hub_licence("cc-by-nc-4.0", gated=False) is LicenceVerdict.NON_COMMERCIAL


@pytest.mark.parametrize(
    "lic", ["llama3.1", "gemma", "openrail", "creativeml-openrail-m", "other", "nvidia-open-model-license"]
)
def test_restricted_licences_need_review(lic):
    assert classify_hub_licence(lic, gated=False) is LicenceVerdict.NEEDS_REVIEW


def test_missing_licence_and_gated_repos_need_review():
    assert classify_hub_licence("", gated=False) is LicenceVerdict.NEEDS_REVIEW
    assert classify_hub_licence("apache-2.0", gated="auto") is LicenceVerdict.NEEDS_REVIEW


def test_licence_read_from_card_then_tags():
    assert hub_licence({"cardData": {"license": "apache-2.0"}}) == "apache-2.0"
    assert hub_licence({"cardData": {}, "tags": ["foo", "license:mit"]}) == "mit"
    assert hub_licence({}) == ""


def test_intake_submits_a_pending_candidate_with_the_claim_recorded():
    q = DiscoveryQueue(titles=TITLES)
    c = intake_hub_metadata(q, _meta(), submitted_by="hf-intake", kind=Kind.MODEL)
    assert c.pending and c.classification is None and c.installed is False
    assert c.source_url == "https://huggingface.co/BAAI/bge-small-en-v1.5"
    assert "hub-claimed" in c.licence and "mit" in c.licence
    assert "5c38ec7c" in c.description
    assert c.suggested is not Classification.UNSUITABLE


@pytest.mark.parametrize(
    "meta",
    [
        _meta(cardData={"license": "cc-by-nc-4.0"}, tags=[]),
        _meta(cardData={"license": "other"}, tags=[]),
        _meta(gated="manual"),
        _meta(cardData={}, tags=[]),
    ],
)
def test_intake_suggests_unsuitable_until_reviewed(meta):
    q = DiscoveryQueue(titles=TITLES)
    c = intake_hub_metadata(q, meta, submitted_by="hf-intake", kind=Kind.MODEL)
    assert c.suggested is Classification.UNSUITABLE
    assert c.classification is None


def test_intake_rejects_metadata_without_a_repo_id():
    with pytest.raises(ValueError):
        intake_hub_metadata(DiscoveryQueue(titles=TITLES), {"sha": "x"}, submitted_by="hf", kind=Kind.MODEL)
