"""Builder for the pinned model manifest: refusals, determinism, check mode.

No network: the HTTP layer is an injected fake.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts import build_model_manifest as b

SHA = "a" * 40
LFS = "b" * 64


def _api(model_id="org/m", sha=SHA, licence="apache-2.0", gated=False, files=None, **kw):
    files = (
        files
        if files is not None
        else [
            {"rfilename": "config.json", "size": 10, "blobId": "c" * 40},
            {
                "rfilename": "w.safetensors",
                "size": 100,
                "blobId": "d" * 40,
                "lfs": {"sha256": LFS, "size": 100, "pointerSize": 134},
            },
        ]
    )
    d = {
        "id": model_id,
        "sha": sha,
        "gated": gated,
        "private": False,
        "cardData": {"license": licence},
        "siblings": files,
    }
    d.update(kw)
    return d


def _fetcher(table):
    def f(repo_id):
        return table[repo_id]

    return f


SPECS = (("org/m", "S", "primary"),)


def test_record_fields_and_hash_labelling():
    rec = b.build_record("org/m", "S", "primary", _api())
    assert rec["revision"] == SHA and rec["licence"] == "apache-2.0"
    assert rec["gated"] is False and rec["tier"] == "S"
    by = {f["path"]: f for f in rec["files"]}
    assert by["w.safetensors"]["sha256"] == LFS
    assert "git_blob_id" not in by["w.safetensors"]
    assert by["config.json"]["git_blob_id"] == "c" * 40
    assert "sha256" not in by["config.json"]  # a blob id is never mislabelled
    assert rec["total_bytes"] == 110


def test_flags_default_false_and_distillation_from_licence_only():
    lic = b"licence text"
    api = _api()
    api["siblings"].append(
        {"rfilename": "LICENSE", "size": len(lic), "blobId": hashlib.sha1(b"blob %d\0" % len(lic) + lic).hexdigest()}
    )
    rec = b.build_record("org/m", "S", "primary", api, licence_text=lic)
    assert rec["can_train"] is False and rec["can_retrieve"] is False
    assert rec["distillation_eligible"] is True
    mit_api = _api(licence="MIT")
    mit_api["siblings"] = api["siblings"]
    mit = b.build_record("org/m", "S", "primary", mit_api, licence_text=lic)
    assert mit["distillation_eligible"] is True and mit["licence"] == "mit"


@pytest.mark.parametrize(
    "api",
    [
        _api(licence="other"),
        _api(licence="cc-by-nc-4.0"),
        _api(gated="manual"),
        _api(gated="auto"),
        _api(sha=None),
        _api(sha="short"),
        _api(files=[]),
        _api(files=[{"rfilename": "../x", "size": 1, "blobId": "c" * 40}]),
        _api(files=[{"rfilename": "/abs", "size": 1, "blobId": "c" * 40}]),
        _api(files=[{"rfilename": "a", "blobId": "c" * 40}]),
        _api(files=[{"rfilename": "a", "size": 1}]),
    ],
)
def test_builder_refuses(api):
    with pytest.raises(b.ManifestRefused):
        b.build_record("org/m", "S", "primary", api)


def test_missing_licence_refused():
    api = _api()
    api["cardData"] = {}
    with pytest.raises(b.ManifestRefused):
        b.build_record("org/m", "S", "primary", api)


def test_unknown_tier_refused():
    with pytest.raises(b.ManifestRefused):
        b.build_record("org/m", "XXL", "primary", _api())


def test_render_is_deterministic_and_sorted():
    specs = (("org/z", "M", "reference"), ("org/a", "S", "primary"))
    t = {"org/z": _api("org/z"), "org/a": _api("org/a")}
    m1 = b.build_manifest(specs, _fetcher(t))
    m2 = b.build_manifest(tuple(reversed(specs)), _fetcher(t))
    assert b.render(m1) == b.render(m2)
    assert [r["id"] for r in m1["models"]] == ["org/a", "org/z"]
    assert b.render(m1).endswith("\n")


def test_main_writes_then_check_reports_no_drift(tmp_path, capsys):
    out = tmp_path / "manifest.json"
    f = _fetcher({"org/m": _api()})
    assert b.main(["--out", str(out)], fetcher=f, specs=SPECS) == 0
    first = out.read_bytes()
    assert b.main(["--out", str(out)], fetcher=f, specs=SPECS) == 0
    assert out.read_bytes() == first  # idempotent
    assert b.main(["--check", "--out", str(out)], fetcher=f, specs=SPECS) == 0


def test_check_detects_drift_and_does_not_write(tmp_path, capsys):
    out = tmp_path / "manifest.json"
    b.main(["--out", str(out)], fetcher=_fetcher({"org/m": _api()}), specs=SPECS)
    before = out.read_bytes()
    drifted = _fetcher({"org/m": _api(sha="e" * 40)})
    assert b.main(["--check", "--out", str(out)], fetcher=drifted, specs=SPECS) == 1
    assert out.read_bytes() == before
    assert "drift" in capsys.readouterr().out.lower()


def test_check_with_missing_manifest_fails(tmp_path):
    rc = b.main(["--check", "--out", str(tmp_path / "nope.json")], fetcher=_fetcher({"org/m": _api()}), specs=SPECS)
    assert rc == 1


def test_main_refusal_exits_nonzero_and_writes_nothing(tmp_path, capsys):
    out = tmp_path / "manifest.json"
    rc = b.main(["--out", str(out)], fetcher=_fetcher({"org/m": _api(licence="other")}), specs=SPECS)
    assert rc != 0 and not out.exists()
    assert "licence" in capsys.readouterr().err.lower()


def test_network_failure_is_nonzero_not_traceback(tmp_path, capsys):
    def boom(_):
        raise OSError("down")

    rc = b.main(["--out", str(tmp_path / "m.json")], fetcher=boom, specs=SPECS)
    assert rc != 0


def test_default_specs_are_exactly_the_ten_requested():
    ids = {i: (t, r) for i, t, r in b.DEFAULT_SPECS}
    assert ids == {
        "Qwen/Qwen3-4B": ("S", "primary"),
        "Qwen/Qwen3-8B": ("M", "primary"),
        "Qwen/Qwen3-32B": ("L", "primary"),
        "Qwen/Qwen3-30B-A3B": ("L", "primary"),
        "Qwen/Qwen3-235B-A22B": ("XL", "primary"),
        "allenai/OLMo-2-1124-7B": ("M", "reference"),
        "microsoft/Phi-4-mini-instruct": ("S", "reference"),
        "mistralai/Mistral-7B-v0.3": ("M", "reference"),
        "Qwen/Qwen3-4B-GGUF": ("S", "quantised_runtime"),
        "Qwen/Qwen3-8B-GGUF": ("M", "quantised_runtime"),
    }


def test_http_fetcher_uses_injected_opener_and_never_sends_auth():
    seen = {}

    class R:
        def read(self):
            return json.dumps(_api()).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout):
        seen["url"] = req.full_url
        seen["headers"] = {k.lower() for k in req.headers}
        return R()

    got = b.http_fetcher(opener)("org/m")
    assert got["sha"] == SHA
    assert seen["url"] == "https://huggingface.co/api/models/org/m?blobs=true"
    assert "authorization" not in seen["headers"]


def test_committed_manifest_is_wellformed():
    p = Path(__file__).resolve().parents[2] / "ml" / "model_manifest" / "manifest.json"
    data = json.loads(p.read_text())
    assert len(data["models"]) == 10
    for r in data["models"]:
        assert len(r["revision"]) == 40 and r["can_train"] is False and r["can_retrieve"] is False
        assert r["licence"] in b.LICENCE_ALLOWLIST and r["gated"] is False
        assert r["total_bytes"] == sum(f["size"] for f in r["files"])
        assert r["distillation_eligible"] is r["licence_file_read"]
        for f in r["files"]:
            assert ("sha256" in f) != ("git_blob_id" in f)
    assert p.stat().st_size < 200_000  # metadata, never weights
