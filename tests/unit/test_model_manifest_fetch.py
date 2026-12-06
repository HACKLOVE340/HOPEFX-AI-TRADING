"""Fetch script: dry-run default, free-space refusal, resume, verification.

The HTTP layer is a fake server; nothing touches the network and the largest
file written is a few hundred bytes.
"""

from __future__ import annotations

import hashlib
import json

import pytest

from scripts import fetch_model_manifest as f

REV = "a" * 40
W = b"weights-bytes-" * 20
C = b'{"cfg": 1}\n'


def _blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _manifest(w=W, c=C, w_sha=None):
    return {
        "schema_version": 1,
        "models": [
            {
                "id": "org/small",
                "tier": "S",
                "role": "primary",
                "revision": REV,
                "licence": "mit",
                "gated": False,
                "total_bytes": len(w) + len(c),
                "can_train": False,
                "can_retrieve": False,
                "distillation_eligible": True,
                "download_approved": True,  # a prior approval; the unapproved path is tested below
                "files": [
                    {"path": "config.json", "size": len(c), "git_blob_id": _blob_id(c)},
                    {"path": "sub/w.safetensors", "size": len(w), "sha256": w_sha or hashlib.sha256(w).hexdigest()},
                ],
            },
            {
                "id": "org/big",
                "tier": "L",
                "role": "primary",
                "revision": "b" * 40,
                "licence": "apache-2.0",
                "gated": False,
                "total_bytes": 10**12,
                "can_train": False,
                "can_retrieve": False,
                "distillation_eligible": True,
                "files": [{"path": "x.safetensors", "size": 10**12, "sha256": "c" * 64}],
            },
        ],
    }


class FakeResp:
    def __init__(self, status, data, headers=None):
        self.status, self._d, self.headers = status, data, headers or {}
        self._pos = 0

    def read(self, n=-1):
        if n is None or n < 0:
            n = len(self._d) - self._pos
        chunk = self._d[self._pos : self._pos + n]
        self._pos += len(chunk)
        return chunk

    def close(self):
        pass


class FakeServer:
    def __init__(self, files, honour_range=True, corrupt=None):
        self.files, self.honour_range, self.corrupt = files, honour_range, corrupt or set()
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, headers):
        self.calls.append((url, dict(headers)))
        key = url
        if key not in self.files:
            return FakeResp(404, b"")
        data = self.files[key]
        if key in self.corrupt:
            data = bytes(b ^ 1 for b in data)
        rng = headers.get("Range")
        if rng and self.honour_range:
            start = int(rng.split("=")[1].rstrip("-"))
            return FakeResp(206, data[start:])
        return FakeResp(200, data)


def _url(repo, path, rev=REV):
    return f"https://huggingface.co/{repo}/resolve/{rev}/{path}"


def _server(**kw):
    return FakeServer({_url("org/small", "config.json"): C, _url("org/small", "sub/w.safetensors"): W}, **kw)


def _free(n):
    return lambda _p: n


def test_dry_run_is_default_downloads_nothing_and_exits_zero(tmp_path, capsys):
    srv = _server()
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    dest = tmp_path / "models"
    rc = f.main(["--manifest", str(mf), "--dest", str(dest)], opener=srv, disk_free=_free(10**15))
    out = capsys.readouterr().out
    assert rc == 0 and srv.calls == [] and not dest.exists()
    assert "DRY RUN" in out and "org/small" in out and "free disk" in out.lower()
    assert str(len(W) + len(C)) in out and "total" in out.lower()


def test_dry_run_with_selection(tmp_path, capsys):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    f.main(["--manifest", str(mf), "--dest", str(tmp_path), "--tier", "S"], opener=_server(), disk_free=_free(1))
    out = capsys.readouterr().out
    assert "org/small" in out and "org/big" not in out


def test_execute_requires_explicit_selection(tmp_path, capsys):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    srv = _server()
    rc = f.main(
        ["--manifest", str(mf), "--dest", str(tmp_path / "d"), "--execute"], opener=srv, disk_free=_free(10**15)
    )
    assert rc == 1
    assert "--execute needs --model, --tier, --dataset, --all or --all-datasets" in capsys.readouterr().err
    assert srv.calls == []


def test_insufficient_space_refuses_before_any_request(tmp_path, capsys):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    srv = _server()
    need = len(W) + len(C)
    # exactly need + margin - 1 -> refuse
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/small",
            "--execute",
            "--margin-bytes",
            "1000",
        ],
        opener=srv,
        disk_free=_free(need + 999),
    )
    assert rc == 2 and srv.calls == []
    assert "insufficient" in capsys.readouterr().err.lower()
    assert not (tmp_path / "d").exists()


def test_exactly_enough_space_proceeds(tmp_path):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    need = len(W) + len(C)
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/small",
            "--execute",
            "--margin-bytes",
            "1000",
        ],
        opener=_server(),
        disk_free=_free(need + 1000),
    )
    assert rc == 0


def test_execute_downloads_pinned_revision_verifies_and_marks_verified(tmp_path):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    srv = _server()
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/small",
            "--execute",
            "--margin-bytes",
            "0",
        ],
        opener=srv,
        disk_free=_free(10**9),
    )
    assert rc == 0
    root = tmp_path / "d" / "org" / "small" / REV
    assert (root / "sub" / "w.safetensors").read_bytes() == W
    assert (root / "config.json").read_bytes() == C
    marker = json.loads((root / ".verified.json").read_text())
    assert marker["id"] == "org/small" and marker["revision"] == REV
    assert all(u.startswith("https://") and f"/resolve/{REV}/" in u for u, _ in srv.calls)
    assert not list(root.rglob("*.part"))
    for _, h in srv.calls:
        assert not any(k.lower() in ("authorization", "cookie") for k in h)


def test_bad_hash_deletes_file_reports_and_writes_no_marker(tmp_path, capsys):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    srv = _server(corrupt={_url("org/small", "sub/w.safetensors")})
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/small",
            "--execute",
            "--margin-bytes",
            "0",
        ],
        opener=srv,
        disk_free=_free(10**9),
    )
    root = tmp_path / "d" / "org" / "small" / REV
    assert rc == 3
    assert not (root / "sub" / "w.safetensors").exists()
    assert not (root / ".verified.json").exists()
    assert "sub/w.safetensors" in capsys.readouterr().err


def test_bad_git_blob_id_is_also_caught(tmp_path):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    srv = _server(corrupt={_url("org/small", "config.json")})
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/small",
            "--execute",
            "--margin-bytes",
            "0",
        ],
        opener=srv,
        disk_free=_free(10**9),
    )
    assert rc == 3 and not (tmp_path / "d" / "org" / "small" / REV / "config.json").exists()


def test_resume_uses_range_and_part_file(tmp_path):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    root = tmp_path / "d" / "org" / "small" / REV / "sub"
    root.mkdir(parents=True)
    (root / "w.safetensors.part").write_bytes(W[:50])
    srv = _server()
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/small",
            "--execute",
            "--margin-bytes",
            "0",
        ],
        opener=srv,
        disk_free=_free(10**9),
    )
    assert rc == 0
    wcalls = [h for u, h in srv.calls if u.endswith("w.safetensors")]
    assert wcalls[0].get("Range") == "bytes=50-"
    assert (root / "w.safetensors").read_bytes() == W


def test_server_ignoring_range_restarts_cleanly(tmp_path):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    root = tmp_path / "d" / "org" / "small" / REV / "sub"
    root.mkdir(parents=True)
    (root / "w.safetensors.part").write_bytes(b"garbage-prefix")
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/small",
            "--execute",
            "--margin-bytes",
            "0",
        ],
        opener=_server(honour_range=False),
        disk_free=_free(10**9),
    )
    assert rc == 0 and (root / "w.safetensors").read_bytes() == W


def test_oversized_part_is_discarded(tmp_path):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    root = tmp_path / "d" / "org" / "small" / REV / "sub"
    root.mkdir(parents=True)
    (root / "w.safetensors.part").write_bytes(W + b"extra")
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/small",
            "--execute",
            "--margin-bytes",
            "0",
        ],
        opener=_server(),
        disk_free=_free(10**9),
    )
    assert rc == 0


def test_already_verified_files_are_not_redownloaded(tmp_path):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    args = [
        "--manifest",
        str(mf),
        "--dest",
        str(tmp_path / "d"),
        "--model",
        "org/small",
        "--execute",
        "--margin-bytes",
        "0",
    ]
    f.main(args, opener=_server(), disk_free=_free(10**9))
    srv = _server()
    assert f.main(args, opener=srv, disk_free=_free(0 + 1)) == 0  # nothing left to need
    assert srv.calls == []


def test_http_error_is_nonzero_and_no_marker(tmp_path):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    srv = FakeServer({})
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/small",
            "--execute",
            "--margin-bytes",
            "0",
        ],
        opener=srv,
        disk_free=_free(10**9),
    )
    assert rc == 3 and not (tmp_path / "d" / "org" / "small" / REV / ".verified.json").exists()


def test_unknown_model_or_tier_is_an_error(tmp_path):
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(_manifest()))
    assert (
        f.main(
            ["--manifest", str(mf), "--dest", str(tmp_path), "--model", "nope/x"], opener=_server(), disk_free=_free(1)
        )
        == 1
    )
    assert (
        f.main(["--manifest", str(mf), "--dest", str(tmp_path), "--tier", "Q"], opener=_server(), disk_free=_free(1))
        == 1
    )


@pytest.mark.parametrize("bad", ["../escape", "/abs", "a/../../b", "a\\b"])
def test_manifest_with_unsafe_path_is_rejected(tmp_path, bad):
    m = _manifest()
    m["models"][0]["files"][0]["path"] = bad
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(m))
    assert f.main(["--manifest", str(mf), "--dest", str(tmp_path)], opener=_server(), disk_free=_free(1)) == 1


def test_manifest_with_bad_revision_is_rejected(tmp_path):
    m = _manifest()
    m["models"][0]["revision"] = "main"
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(m))
    assert f.main(["--manifest", str(mf), "--dest", str(tmp_path)], opener=_server(), disk_free=_free(1)) == 1


def test_default_dest_honours_env_and_is_gitignored(monkeypatch, tmp_path):
    monkeypatch.setenv("HOPEFX_MODEL_DIR", str(tmp_path / "x"))
    assert f.default_dest() == tmp_path / "x"
    monkeypatch.delenv("HOPEFX_MODEL_DIR")
    assert f.default_dest() == f.REPO_ROOT / ".cache" / "hopefx-models"
    ignore = (f.REPO_ROOT / ".gitignore").read_text().splitlines()
    assert "/.cache/" in ignore or ".cache/" in ignore


def test_free_space_probe_walks_to_existing_ancestor(tmp_path):
    assert f.free_bytes(tmp_path / "a" / "b" / "c") > 0


def test_urllib_opener_never_attaches_credentials_and_honours_headers(monkeypatch):
    seen = {}

    class R:
        status = 200
        headers = {}

        def read(self, n=-1):
            return b""

        def close(self):
            pass

    def fake_urlopen(req, timeout):
        seen["h"] = {k.lower(): v for k, v in req.header_items()}
        seen["url"] = req.full_url
        return R()

    monkeypatch.setenv("HF_TOKEN", "should-never-be-sent")
    monkeypatch.setattr(f.urllib.request, "urlopen", fake_urlopen)
    f.urllib_opener("https://huggingface.co/x", {"Range": "bytes=5-"})
    assert "authorization" not in seen["h"] and seen["h"]["range"] == "bytes=5-"
    assert "should-never-be-sent" not in json.dumps(seen)


def test_non_https_url_refused():
    with pytest.raises(ValueError):
        f.urllib_opener("http://huggingface.co/x", {})
