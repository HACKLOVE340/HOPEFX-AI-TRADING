"""download_approved gate and dataset support in the manifest fetch script.

No network: the HTTP layer is a fake, files are a few bytes.
"""

from __future__ import annotations

import hashlib
import json

from scripts import fetch_model_manifest as f

REV = "a" * 40
D = b"rows,of,data\n" * 5
MREV = "b" * 40
M = b"cfg"


def _blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _manifest(model_approved=False, ds_approved=False):
    def flag(v):
        return {"download_approved": v} if v is not None else {}

    return {
        "schema_version": 2,
        "models": [
            {
                "id": "org/m",
                "tier": "S",
                "role": "primary",
                "revision": MREV,
                "licence": "mit",
                "gated": False,
                "total_bytes": len(M),
                "can_train": False,
                "can_retrieve": False,
                "distillation_eligible": False,
                "files": [{"path": "config.json", "size": len(M), "git_blob_id": _blob_id(M)}],
                **flag(model_approved),
            }
        ],
        "datasets": [
            {
                "id": "org/d",
                "purpose": "eval",
                "revision": REV,
                "licence": "mit",
                "gated": False,
                "total_bytes": len(D),
                "can_train": False,
                "can_retrieve": False,
                "licence_text_read": False,
                "files": [{"path": "data/t.csv", "size": len(D), "sha256": hashlib.sha256(D).hexdigest()}],
                **flag(ds_approved),
            }
        ],
    }


class Resp:
    def __init__(self, data):
        self.status, self._d, self._p = 200, data, 0

    def read(self, n=-1):
        n = len(self._d) - self._p if n is None or n < 0 else n
        c = self._d[self._p : self._p + n]
        self._p += len(c)
        return c

    def close(self):
        pass


class Server:
    def __init__(self):
        self.calls = []
        self.files = {
            f"https://huggingface.co/datasets/org/d/resolve/{REV}/data/t.csv": D,
            f"https://huggingface.co/org/m/resolve/{MREV}/config.json": M,
        }

    def __call__(self, url, headers):
        self.calls.append(url)
        return Resp(self.files[url])


def _mf(tmp_path, **kw):
    p = tmp_path / "m.json"
    p.write_text(json.dumps(_manifest(**kw)))
    return p


def _run(tmp_path, argv, mf, srv=None):
    srv = srv or Server()
    base = ["--manifest", str(mf), "--dest", str(tmp_path / "d"), "--margin-bytes", "0"]
    return f.main(base + argv, opener=srv, disk_free=lambda _p: 10**9), srv


def test_dry_run_shows_flag_state_and_downloads_nothing(tmp_path, capsys):
    rc, srv = _run(tmp_path, [], _mf(tmp_path))
    out = capsys.readouterr().out
    assert rc == 0 and srv.calls == []
    assert "download_approved=false" in out and "org/d" in out and "org/m" in out
    assert "--i-have-read-the-licence" in out and "--approved-run" in out


def test_dry_run_shows_true_for_approved(tmp_path, capsys):
    _run(tmp_path, ["--model", "org/m"], _mf(tmp_path, model_approved=True))
    assert "download_approved=true" in capsys.readouterr().out


def test_execute_refused_when_unapproved_model(tmp_path, capsys):
    rc, srv = _run(tmp_path, ["--model", "org/m", "--execute"], _mf(tmp_path))
    assert rc == 4 and srv.calls == []
    assert "download_approved" in capsys.readouterr().err and not (tmp_path / "d").exists()


def test_execute_refused_when_unapproved_dataset(tmp_path, capsys):
    rc, srv = _run(tmp_path, ["--dataset", "org/d", "--execute"], _mf(tmp_path))
    err = capsys.readouterr().err
    assert rc == f.EXIT_APPROVAL_REFUSED == 4
    assert "REFUSED: download_approved is false for org/d" in err
    assert "--i-have-read-the-licence" in err and "--approved-run" in err
    assert srv.calls == [] and not (tmp_path / "d").exists()


def test_missing_flag_is_treated_as_unapproved(tmp_path, capsys):
    mf = _mf(tmp_path, model_approved=None)
    rc, srv = _run(tmp_path, ["--model", "org/m", "--execute"], mf)
    err = capsys.readouterr().err
    assert rc == f.EXIT_APPROVAL_REFUSED
    assert "REFUSED: download_approved is false for org/m" in err
    assert srv.calls == []


def test_only_one_of_the_two_flags_is_not_enough(tmp_path, capsys):
    rc, srv = _run(tmp_path, ["--model", "org/m", "--execute", "--i-have-read-the-licence"], _mf(tmp_path))
    assert rc == 4 and srv.calls == []
    assert "--approved-run" in capsys.readouterr().err
    rc, srv = _run(tmp_path, ["--model", "org/m", "--execute", "--approved-run", "run-1"], _mf(tmp_path))
    assert rc == 4 and srv.calls == []


def test_both_flags_allow_download_and_are_recorded(tmp_path):
    mf = _mf(tmp_path)
    args = ["--model", "org/m", "--execute", "--i-have-read-the-licence", "--approved-run", "run-2026-12-03"]
    rc, srv = _run(tmp_path, args, mf)
    assert rc == 0 and len(srv.calls) == 1
    marker = json.loads((tmp_path / "d" / "org" / "m" / MREV / ".verified.json").read_text())
    assert marker["approval"] == {
        "download_approved": False,
        "licence_read_ack": True,
        "approved_run": "run-2026-12-03",
    }


def test_blank_or_bad_run_id_is_refused(tmp_path, capsys):
    for bad in ("", "  ", "a b", "x" * 200):
        rc, srv = _run(
            tmp_path,
            ["--model", "org/m", "--execute", "--i-have-read-the-licence", "--approved-run", bad],
            _mf(tmp_path),
        )
        err = capsys.readouterr().err
        assert rc == f.EXIT_APPROVAL_REFUSED, bad
        # the licence flag WAS given, so the refusal must name only the run id as missing
        assert "missing --approved-run <id>" in err and "--i-have-read-the-licence" not in err, bad
        assert srv.calls == [], bad


def test_approved_record_needs_no_flags(tmp_path):
    rc, srv = _run(tmp_path, ["--model", "org/m", "--execute"], _mf(tmp_path, model_approved=True))
    assert rc == 0 and len(srv.calls) == 1
    marker = json.loads((tmp_path / "d" / "org" / "m" / MREV / ".verified.json").read_text())
    assert marker["approval"] == {"download_approved": True, "licence_read_ack": False, "approved_run": None}


def test_dataset_download_uses_datasets_url_and_layout(tmp_path):
    args = ["--dataset", "org/d", "--execute", "--i-have-read-the-licence", "--approved-run", "r1"]
    rc, srv = _run(tmp_path, args, _mf(tmp_path))
    assert rc == 0
    assert srv.calls == [f"https://huggingface.co/datasets/org/d/resolve/{REV}/data/t.csv"]
    root = tmp_path / "d" / "datasets" / "org" / "d" / REV
    assert (root / "data" / "t.csv").read_bytes() == D
    assert json.loads((root / ".verified.json").read_text())["approval"]["approved_run"] == "r1"


def test_free_space_refusal_still_applies_after_approval(tmp_path, capsys):
    srv = Server()
    mf = _mf(tmp_path)
    rc = f.main(
        [
            "--manifest",
            str(mf),
            "--dest",
            str(tmp_path / "d"),
            "--model",
            "org/m",
            "--execute",
            "--i-have-read-the-licence",
            "--approved-run",
            "r",
            "--margin-bytes",
            "1000",
        ],
        opener=srv,
        disk_free=lambda _p: 10,
    )
    err = capsys.readouterr().err
    assert rc == 2
    assert "REFUSED: insufficient free space" in err and "have 10" in err
    assert srv.calls == []


def test_unknown_dataset_is_an_error(tmp_path):
    rc, _ = _run(tmp_path, ["--dataset", "nope/x"], _mf(tmp_path))
    assert rc == 1


def test_bad_dataset_record_is_a_manifest_error(tmp_path):
    m = _manifest()
    m["datasets"][0]["revision"] = "short"
    p = tmp_path / "m.json"
    p.write_text(json.dumps(m))
    rc, _ = _run(tmp_path, [], p)
    assert rc == 1


def test_committed_manifest_loads_and_nothing_is_approved():
    data = f.load_manifest(f.DEFAULT_MANIFEST)
    assert data["datasets"] and all(r.get("download_approved") is False for r in data["models"] + data["datasets"])
