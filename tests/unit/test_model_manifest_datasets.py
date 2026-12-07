"""Pinned dataset records and licence-file evidence in the model manifest.

No network: every fetch is an injected fake. Datasets are metadata only.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts import build_model_manifest as b

SHA = "a" * 40
LFS = "b" * 64
LIC = b"Apache License\nVersion 2.0\n"


def _blob(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _ds(ds_id="org/d", sha=SHA, licence="cc-by-4.0", gated=False, files=None, **kw):
    files = (
        files
        if files is not None
        else [
            {"rfilename": "README.md", "size": 10, "blobId": "c" * 40},
            {"rfilename": "train.parquet", "size": 100, "blobId": "d" * 40, "lfs": {"sha256": LFS, "size": 100}},
        ]
    )
    d = {"id": ds_id, "sha": sha, "gated": gated, "private": False, "cardData": {"license": licence}, "siblings": files}
    d.update(kw)
    return d


def _model(licence="apache-2.0", with_licence=True, name="LICENSE"):
    files = [{"rfilename": "config.json", "size": 10, "blobId": "c" * 40}]
    if with_licence:
        files.append({"rfilename": name, "size": len(LIC), "blobId": _blob(LIC)})
    return {
        "id": "org/m",
        "sha": SHA,
        "gated": False,
        "private": False,
        "cardData": {"license": licence},
        "siblings": files,
    }


# ---- datasets --------------------------------------------------------------


def test_dataset_record_fields_and_flags():
    rec = b.build_dataset_record("org/d", "eval", _ds())
    assert rec["revision"] == SHA and rec["licence"] == "cc-by-4.0" and rec["gated"] is False
    assert rec["purpose"] == "eval" and rec["total_bytes"] == 110
    by = {f["path"]: f for f in rec["files"]}
    assert by["train.parquet"]["sha256"] == LFS and "git_blob_id" not in by["train.parquet"]
    assert by["README.md"]["git_blob_id"] == "c" * 40 and "sha256" not in by["README.md"]
    assert rec["can_train"] is False and rec["can_retrieve"] is False
    assert rec["licence_text_read"] is False and rec["download_approved"] is False


@pytest.mark.parametrize(
    "licence", ["apache-2.0", "mit", "cc-by-4.0", "cc-by-sa-4.0", "bsd-3-clause", "bsd-2-clause", "cc0-1.0", "MIT"]
)
def test_dataset_allowlisted_licences_pass(licence):
    assert b.build_dataset_record("org/d", "eval", _ds(licence=licence))["licence"] == licence.lower()


def test_dataset_list_licence_with_one_entry_is_accepted():
    assert b.build_dataset_record("org/d", "eval", _ds(licence=["mit"]))["licence"] == "mit"


@pytest.mark.parametrize(
    "api",
    [
        _ds(licence="other"),
        _ds(licence="cc-by-nc-4.0"),
        _ds(licence="gpl-3.0"),
        _ds(licence=["mit", "apache-2.0"]),
        _ds(licence=[]),
        _ds(licence=""),
        _ds(gated="auto"),
        _ds(gated="manual"),
        _ds(sha=None),
        _ds(sha="short"),
        _ds(files=[]),
        _ds(files=[{"rfilename": "../x", "size": 1, "blobId": "c" * 40}]),
        _ds(private=True),
    ],
)
def test_dataset_refusals(api):
    with pytest.raises(b.ManifestRefused):
        b.build_dataset_record("org/d", "eval", api)


def test_dataset_without_licence_tag_refused():
    api = _ds()
    api["cardData"] = {}
    with pytest.raises(b.ManifestRefused):
        b.build_dataset_record("org/d", "eval", api)


def test_dataset_unknown_purpose_refused():
    with pytest.raises(b.ManifestRefused):
        b.build_dataset_record("org/d", "trading", _ds())


@pytest.mark.parametrize(
    "ds_id",
    [
        "betterup/candor-tabular",
        "BetterUp/CANDOR",
        "someone/dukascopy-ticks",
        "x/Dukascopy_XAUUSD",
        "org/live-trading-logs",
        "org/user-data-export",
    ],
)
def test_excluded_ids_refused_even_when_otherwise_clean(ds_id):
    with pytest.raises(b.ManifestRefused, match="excluded"):
        b.build_dataset_record(ds_id, "eval", _ds(ds_id))


def test_known_unresolved_ids_refused_with_reason():
    assert set(b.KNOWN_UNRESOLVED) == {"NousResearch/hermes-function-calling-v1", "HuggingFaceH4/mt_bench_prompts"}
    for ds_id, reason in b.KNOWN_UNRESOLVED.items():
        assert reason
        with pytest.raises(b.ManifestRefused, match="unresolved"):
            b.build_dataset_record(ds_id, "eval", _ds(ds_id))


def test_default_dataset_specs_are_exactly_the_eight_approved():
    assert {i: p for i, p in b.DEFAULT_DATASET_SPECS} == {
        "nvidia/Aegis-AI-Content-Safety-Dataset-2.0": "safety",
        "nvidia/HelpSteer3": "preference",
        "TIGER-Lab/MMLU-Pro": "eval",
        "openai/gsm8k": "eval",
        "truthfulqa/truthful_qa": "eval",
        "JailbreakBench/JBB-Behaviors": "safety",
        "deepset/prompt-injections": "safety",
        "zeroshot/twitter-financial-news-sentiment": "eval",
    }


def test_dataset_api_url_and_no_auth():
    seen = {}

    class R:
        def read(self):
            return json.dumps(_ds()).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout):
        seen["url"] = req.full_url
        seen["h"] = {k.lower() for k in req.headers}
        return R()

    assert b.dataset_http_fetcher(opener)("org/d")["sha"] == SHA
    assert seen["url"] == "https://huggingface.co/api/datasets/org/d?blobs=true"
    assert "authorization" not in seen["h"]


def test_manifest_has_datasets_key_sorted_and_deterministic():
    t = {"org/z": _ds("org/z"), "org/a": _ds("org/a")}
    specs = (("org/z", "eval"), ("org/a", "safety"))
    m1 = b.build_manifest((), lambda r: {}, dataset_specs=specs, dataset_fetcher=lambda r: t[r])
    m2 = b.build_manifest((), lambda r: {}, dataset_specs=tuple(reversed(specs)), dataset_fetcher=lambda r: t[r])
    assert b.render(m1) == b.render(m2)
    assert [d["id"] for d in m1["datasets"]] == ["org/a", "org/z"]


def test_dataset_specs_without_fetcher_is_an_error():
    with pytest.raises(b.ManifestRefused):
        b.build_manifest((), lambda r: {}, dataset_specs=(("org/d", "eval"),))


# ---- licence-file evidence for models --------------------------------------


def test_licence_file_read_sets_evidence_and_eligibility():
    rec = b.build_record("org/m", "S", "primary", _model(), licence_text=LIC)
    assert rec["licence_file_read"] is True
    assert rec["licence_file_name"] == "LICENSE"
    assert rec["licence_file_sha256"] == hashlib.sha256(LIC).hexdigest()
    assert rec["licence_file_bytes"] == len(LIC)
    assert rec["distillation_eligible"] is True and rec["distillation_block_reason"] is None
    assert rec["download_approved"] is False


@pytest.mark.parametrize("name", ["LICENSE", "LICENSE.md", "LICENSE.txt"])
def test_all_three_licence_file_names_are_found(name):
    assert b.find_licence_file(_model(name=name)) == name


def test_no_licence_file_means_not_read_and_not_eligible():
    rec = b.build_record("org/m", "S", "primary", _model(with_licence=False))
    assert rec["licence_file_read"] is False
    assert rec["licence_file_sha256"] is None and rec["licence_file_bytes"] is None
    assert rec["distillation_eligible"] is False and rec["distillation_block_reason"] == "no_licence_file"
    assert rec["licence"] == "apache-2.0"  # the allowlist is not weakened or relabelled


def test_notice_md_is_not_a_licence_file():
    api = _model(with_licence=False)
    api["siblings"].append({"rfilename": "NOTICE.md", "size": 5, "blobId": "e" * 40})
    assert b.find_licence_file(api) is None


def test_licence_file_present_but_text_not_supplied_is_not_read():
    rec = b.build_record("org/m", "S", "primary", _model())
    assert rec["licence_file_read"] is False and rec["distillation_eligible"] is False
    assert rec["distillation_block_reason"] == "licence_file_not_fetched"


def test_licence_text_must_match_the_pinned_blob_id():
    with pytest.raises(b.ManifestRefused, match="does not match"):
        b.build_record("org/m", "S", "primary", _model(), licence_text=LIC + b"tamper")


def test_licence_text_checked_against_lfs_sha256_when_lfs():
    api = _model()
    api["siblings"][-1]["lfs"] = {"sha256": hashlib.sha256(LIC).hexdigest(), "size": len(LIC)}
    assert b.build_record("org/m", "S", "primary", api, licence_text=LIC)["licence_file_read"] is True
    api["siblings"][-1]["lfs"] = {"sha256": "0" * 64, "size": len(LIC)}
    with pytest.raises(b.ManifestRefused):
        b.build_record("org/m", "S", "primary", api, licence_text=LIC)


def test_oversized_licence_file_is_not_fetched_nor_read():
    api = _model()
    api["siblings"][-1]["size"] = b.MAX_LICENCE_BYTES + 1
    rec = b.build_record("org/m", "S", "primary", api)
    assert rec["licence_file_read"] is False and rec["distillation_block_reason"] == "licence_file_too_large"


def test_non_allowlisted_licence_still_refused_even_with_file():
    with pytest.raises(b.ManifestRefused):
        b.build_record("org/m", "S", "primary", _model(licence="other"), licence_text=LIC)


def test_build_manifest_fetches_licence_file_at_pinned_sha():
    calls = []

    def ff(repo, rev, name):
        calls.append((repo, rev, name))
        return LIC

    m = b.build_manifest((("org/m", "S", "primary"),), lambda r: _model(), file_fetcher=ff)
    assert calls == [("org/m", SHA, "LICENSE")]
    assert m["models"][0]["licence_file_read"] is True and m["datasets"] == []


def test_licence_file_fetcher_url_and_size_cap():
    seen = {}

    class R:
        def __init__(self, n):
            self.n = n

        def read(self, k=-1):
            return b"x" * min(self.n, k if k and k > 0 else self.n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout):
        seen["url"] = req.full_url
        seen["h"] = {k.lower() for k in req.headers}
        return R(10)

    assert b.licence_file_fetcher(opener)("org/m", SHA, "LICENSE") == b"x" * 10
    assert seen["url"] == f"https://huggingface.co/org/m/resolve/{SHA}/LICENSE"
    assert "authorization" not in seen["h"]
    with pytest.raises(b.ManifestRefused):
        b.licence_file_fetcher(lambda r, timeout: R(b.MAX_LICENCE_BYTES + 5))("org/m", SHA, "LICENSE")


def test_main_check_roundtrip_with_datasets(tmp_path):
    out = tmp_path / "m.json"
    kw = {
        "fetcher": lambda r: _model(),
        "file_fetcher": lambda r, v, n: LIC,
        "dataset_fetcher": lambda r: _ds(r),
        "specs": (("org/m", "S", "primary"),),
        "dataset_specs": (("org/d", "eval"),),
    }
    assert b.main(["--out", str(out)], **kw) == 0
    first = out.read_bytes()
    assert b.main(["--out", str(out)], **kw) == 0 and out.read_bytes() == first
    assert b.main(["--check", "--out", str(out)], **kw) == 0
    assert b.main(["--check", "--out", str(out)], **{**kw, "file_fetcher": lambda r, v, n: LIC}) == 0


def test_main_refuses_whole_run_on_a_gated_dataset(tmp_path, capsys):
    out = tmp_path / "m.json"
    rc = b.main(
        ["--out", str(out)],
        fetcher=lambda r: _model(),
        file_fetcher=lambda r, v, n: LIC,
        dataset_fetcher=lambda r: _ds(r, gated="auto"),
        specs=(("org/m", "S", "primary"),),
        dataset_specs=(("org/d", "eval"),),
    )
    assert rc == 2 and not out.exists() and "gated" in capsys.readouterr().err


# ---- the committed manifest --------------------------------------------------

_MANIFEST = Path(__file__).resolve().parents[2] / "ml" / "model_manifest" / "manifest.json"


def test_committed_manifest_datasets_are_exactly_the_approved_set_and_pinned():
    data = json.loads(_MANIFEST.read_text())
    ds = {d["id"]: d for d in data["datasets"]}
    assert set(ds) == {i for i, _ in b.DEFAULT_DATASET_SPECS}
    for d in ds.values():
        assert len(d["revision"]) == 40 and d["gated"] is False
        assert b._licence_allowed(d["licence"])
        assert d["can_train"] is False and d["can_retrieve"] is False
        assert d["licence_text_read"] is False and d["download_approved"] is False
        assert d["total_bytes"] == sum(f["size"] for f in d["files"])
        for f in d["files"]:
            assert ("sha256" in f) != ("git_blob_id" in f)


def test_committed_manifest_contains_no_excluded_or_unresolved_ids():
    data = json.loads(_MANIFEST.read_text())
    ids = [r["id"] for r in data["models"]] + [d["id"] for d in data["datasets"]]
    for i in ids:
        assert not b.is_excluded(i), i
        assert i not in b.KNOWN_UNRESOLVED
    blob = _MANIFEST.read_text().lower()
    assert "candor" not in blob and "dukascopy" not in blob


def test_committed_models_eligibility_follows_licence_file_evidence():
    data = json.loads(_MANIFEST.read_text())
    for r in data["models"]:
        assert r["download_approved"] is False
        if r["licence_file_read"]:
            assert len(r["licence_file_sha256"]) == 64 and r["licence_file_bytes"] > 0
            assert r["distillation_eligible"] is True
        else:
            assert r["distillation_eligible"] is False and r["distillation_block_reason"] == "no_licence_file"
    mistral = next(r for r in data["models"] if r["id"] == "mistralai/Mistral-7B-v0.3")
    assert mistral["distillation_eligible"] is False and mistral["licence_file_read"] is False
