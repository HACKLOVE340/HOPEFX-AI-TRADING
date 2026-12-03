"""File selection (--include / --exclude) in the manifest fetch script.

No network: the HTTP layer is a fake server and every file is a few bytes.
"""

from __future__ import annotations

import hashlib
import json

from scripts import fetch_model_manifest as f

REV = "a" * 40
LIC = b"Apache License 2.0\n"
README = b"# readme\n"
PARAMS = b'{"temp": 0.6}\n'
Q4 = b"q4-weights-" * 30
Q8 = b"q8-weights-" * 90
ID = "org/m-GGUF"


def _blob(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _files():
    return [
        {"path": "LICENSE", "size": len(LIC), "git_blob_id": _blob(LIC)},
        {"path": "README.md", "size": len(README), "git_blob_id": _blob(README)},
        {"path": "params", "size": len(PARAMS), "git_blob_id": _blob(PARAMS)},
        {"path": "m-Q4_K_M.gguf", "size": len(Q4), "sha256": _sha(Q4)},
        {"path": "m-Q8_0.gguf", "size": len(Q8), "sha256": _sha(Q8)},
    ]


def _manifest(approved=True):
    files = _files()
    return {
        "schema_version": 2,
        "models": [
            {
                "id": ID,
                "tier": "S",
                "role": "quantised_runtime",
                "revision": REV,
                "licence": "apache-2.0",
                "gated": False,
                "total_bytes": sum(x["size"] for x in files),
                "can_train": False,
                "can_retrieve": False,
                "distillation_eligible": True,
                "download_approved": approved,
                "files": files,
            }
        ],
    }


class _Resp:
    def __init__(self, data):
        self._d, self.status = data, 200
        self._pos = 0

    def read(self, n=-1):
        if n is None or n < 0:
            n = len(self._d) - self._pos
        chunk = self._d[self._pos : self._pos + n]
        self._pos += len(chunk)
        return chunk

    def close(self):
        pass


class _Server:
    def __init__(self):
        self.data = {f"https://huggingface.co/{ID}/resolve/{REV}/{p}": d for p, d in _DATA.items()}
        self.calls: list[str] = []

    def __call__(self, url, headers):
        self.calls.append(url)
        return _Resp(self.data[url])


_DATA = {"LICENSE": LIC, "README.md": README, "params": PARAMS, "m-Q4_K_M.gguf": Q4, "m-Q8_0.gguf": Q8}
SEL = ["--include", "m-Q4_K_M.gguf", "--include", "LICENSE", "--include", "README.md", "--include", "params"]


def _mf(tmp_path, approved=True):
    p = tmp_path / "m.json"
    p.write_text(json.dumps(_manifest(approved)))
    return p


def _paths(srv):
    return sorted(u.rsplit("/", 1)[1] for u in srv.calls)


def _free(n):
    return lambda _p: n


def test_only_selected_files_are_requested(tmp_path):
    srv = _Server()
    rc = f.main(
        ["--manifest", str(_mf(tmp_path)), "--dest", str(tmp_path / "d"), "--model", ID, *SEL, "--execute"],
        opener=srv,
        disk_free=_free(10**12),
    )
    assert rc == 0
    assert _paths(srv) == ["LICENSE", "README.md", "m-Q4_K_M.gguf", "params"]
    root = tmp_path / "d" / "org" / "m-GGUF" / REV
    assert (root / "m-Q4_K_M.gguf").exists() and not (root / "m-Q8_0.gguf").exists()


def test_dry_run_plans_selected_bytes_only_and_downloads_nothing(tmp_path, capsys):
    srv = _Server()
    rc = f.main(
        ["--manifest", str(_mf(tmp_path)), "--dest", str(tmp_path / "d"), "--model", ID, *SEL],
        opener=srv,
        disk_free=_free(10**12),
    )
    out = capsys.readouterr().out
    selected = len(LIC) + len(README) + len(PARAMS) + len(Q4)
    assert rc == 0 and srv.calls == []
    assert f"total bytes: {selected} " in out and "files=4" in out
    assert str(selected + len(Q8)) not in out


def test_free_space_uses_selected_bytes_only(tmp_path, capsys):
    selected = len(LIC) + len(README) + len(PARAMS) + len(Q4)
    full = selected + len(Q8)
    margin = 100
    mf = str(_mf(tmp_path))
    tail = ["--model", ID, *SEL, "--execute", "--margin-bytes", str(margin)]
    args = ["--manifest", mf, "--dest", str(tmp_path / "d"), *tail]
    # fits the selection exactly, would not fit the whole repository
    assert selected < full
    srv = _Server()
    assert f.main(args, opener=srv, disk_free=_free(selected + margin)) == 0
    # one byte short of the selection is refused before any request
    srv2 = _Server()
    rc = f.main(
        ["--manifest", mf, "--dest", str(tmp_path / "e"), *tail],
        opener=srv2,
        disk_free=_free(selected + margin - 1),
    )
    assert rc == 2 and srv2.calls == [] and "insufficient free space" in capsys.readouterr().err


def test_unapproved_selection_is_still_refused(tmp_path, capsys):
    srv = _Server()
    rc = f.main(
        ["--manifest", str(_mf(tmp_path, approved=False)), "--dest", str(tmp_path / "d"), "--model", ID, *SEL]
        + ["--execute"],
        opener=srv,
        disk_free=_free(10**12),
    )
    assert rc == f.EXIT_APPROVAL_REFUSED and srv.calls == []
    assert "REFUSED" in capsys.readouterr().err


def test_unapproved_selection_with_both_flags_downloads_and_records_them(tmp_path):
    srv = _Server()
    rc = f.main(
        ["--manifest", str(_mf(tmp_path, approved=False)), "--dest", str(tmp_path / "d"), "--model", ID, *SEL]
        + ["--execute", "--i-have-read-the-licence", "--approved-run", "r1"],
        opener=srv,
        disk_free=_free(10**12),
    )
    marker = json.loads((tmp_path / "d" / "org" / "m-GGUF" / REV / ".verified.json").read_text())
    assert rc == 0 and marker["approval"]["approved_run"] == "r1"


def test_selection_matching_no_file_is_refused_with_a_message(tmp_path, capsys):
    srv = _Server()
    for extra in ([], ["--execute"]):
        rc = f.main(
            ["--manifest", str(_mf(tmp_path)), "--dest", str(tmp_path / "d"), "--model", ID]
            + ["--include", "nope-*.gguf", *extra],
            opener=srv,
            disk_free=_free(10**12),
        )
        err = capsys.readouterr().err
        assert rc == 1 and srv.calls == []
        assert ID in err and "matches no file" in err and "nope-*.gguf" in err


def test_exclude_applies_after_include(tmp_path):
    srv = _Server()
    rc = f.main(
        ["--manifest", str(_mf(tmp_path)), "--dest", str(tmp_path / "d"), "--model", ID]
        + ["--include", "*.gguf", "--include", "LICENSE", "--exclude", "*Q8*", "--execute"],
        opener=srv,
        disk_free=_free(10**12),
    )
    assert rc == 0 and _paths(srv) == ["LICENSE", "m-Q4_K_M.gguf"]


def test_exclude_alone_removes_from_everything(tmp_path):
    srv = _Server()
    rc = f.main(
        ["--manifest", str(_mf(tmp_path)), "--dest", str(tmp_path / "d"), "--model", ID]
        + ["--exclude", "*.gguf", "--execute"],
        opener=srv,
        disk_free=_free(10**12),
    )
    assert rc == 0 and _paths(srv) == ["LICENSE", "README.md", "params"]


def test_marker_records_selection_and_says_partial(tmp_path):
    f.main(
        ["--manifest", str(_mf(tmp_path)), "--dest", str(tmp_path / "d"), "--model", ID, *SEL, "--execute"],
        opener=_Server(),
        disk_free=_free(10**12),
    )
    marker = json.loads((tmp_path / "d" / "org" / "m-GGUF" / REV / ".verified.json").read_text())
    sel = marker["selection"]
    assert sel["partial"] is True and sel["manifest_file_count"] == 5 and sel["verified_file_count"] == 4
    assert sel["include"] == ["m-Q4_K_M.gguf", "LICENSE", "README.md", "params"] and sel["exclude"] == []
    assert "NOT" in sel["scope"] and "m-Q8_0.gguf" in sel["unverified_files"]
    assert sorted(x["path"] for x in marker["files"]) == ["LICENSE", "README.md", "m-Q4_K_M.gguf", "params"]


def test_partial_marker_does_not_hide_a_different_selection(tmp_path):
    base = ["--manifest", str(_mf(tmp_path)), "--dest", str(tmp_path / "d"), "--model", ID, "--execute"]
    kw = {"disk_free": _free(10**12)}
    assert f.main([*base, *SEL], opener=_Server(), **kw) == 0
    srv = _Server()
    assert f.main([*base, "--include", "m-Q8_0.gguf"], opener=srv, **kw) == 0
    assert _paths(srv) == ["m-Q8_0.gguf"]
    marker = json.loads((tmp_path / "d" / "org" / "m-GGUF" / REV / ".verified.json").read_text())
    assert marker["selection"]["partial"] is False and len(marker["files"]) == 5
    # now everything is covered: a re-run requests nothing
    srv2 = _Server()
    assert f.main([*base, "--include", "m-Q8_0.gguf"], opener=srv2, **kw) == 0 and srv2.calls == []


def test_full_download_marker_has_no_selection_block(tmp_path):
    f.main(
        ["--manifest", str(_mf(tmp_path)), "--dest", str(tmp_path / "d"), "--model", ID, "--execute"],
        opener=_Server(),
        disk_free=_free(10**12),
    )
    marker = json.loads((tmp_path / "d" / "org" / "m-GGUF" / REV / ".verified.json").read_text())
    assert "selection" not in marker and len(marker["files"]) == 5


def test_repeated_include_on_nested_path_matches_basename_or_full_path(tmp_path):
    p = _mf(tmp_path)
    m = json.loads(p.read_text())
    m["models"][0]["files"][2]["path"] = "sub/params"
    p.write_text(json.dumps(m))
    srv = _Server()
    srv.data[f"https://huggingface.co/{ID}/resolve/{REV}/sub/params"] = PARAMS
    rc = f.main(
        ["--manifest", str(p), "--dest", str(tmp_path / "d"), "--model", ID, "--include", "params", "--execute"],
        opener=srv,
        disk_free=_free(10**12),
    )
    assert rc == 0 and _paths(srv) == ["params"]
