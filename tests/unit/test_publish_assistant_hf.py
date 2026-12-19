# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""``scripts/publish_assistant_hf.py`` uploads only with approval, to a private repo, boundary-clean data.

Owner rule 63.7 / directive 71: nothing leaves without the owner's approval for that run, and
trading data never goes to Hugging Face. Every test uses a fake Hub API; nothing touches the
network. The order matters: a refusal must happen before any API object is even created.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO / "scripts"))

import build_assistant_sft_data as b
import publish_assistant_hf as pub

NOW = dt.datetime(2026, 12, 18, 9, 0, tzinfo=dt.UTC)
REPO_ID = "owner/hopefx-assistant"
TOKEN = "hf_FAKEtokenFORtests1234567890"  # pragma: allowlist secret
GGUF = "hopefx-assistant-S-q4_k_m.gguf"
LONG = " This sentence pads the section so it clears the minimum answer length the builder keeps." * 3


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _fixture_repo(root: Path) -> Path:
    repo = root / "repo"
    (repo / "ml" / "benchmark").mkdir(parents=True)
    (repo / "ml" / "benchmark" / "data.py").write_text("FROZEN_TEST_START = dt.date(2024, 7, 10)\n")
    (repo / "docs").mkdir()
    (repo / "docs" / "SAFETY.md").write_text(
        "# Safety\n\n## Kill switch\n\nThe kill switch stops new orders." + LONG + "\n", encoding="utf-8"
    )
    return repo


def _make_run(root: Path, *, boundary_clean: bool) -> Path:
    """A finished training run and its export, as the Colab path writes them."""
    run = root / "run"
    data = run / "data"
    b.build(_fixture_repo(root), data, exclude_eval=False, tool_data=False, boundary_clean=boundary_clean)
    (run / "train.jsonl").write_bytes((data / "train.jsonl").read_bytes())
    manifest = json.loads((data / "data_manifest.json").read_text())
    summary = {"status": "TRAINED", "boundary_clean": manifest["boundary"]["boundary_clean"], "data": manifest}
    (run / "summary.json").write_text(json.dumps(summary))
    exp = run / "gguf-q4_k_m-20261218"
    exp.mkdir()
    (exp / GGUF).write_bytes(b"GGUF" + b"\0" * 64)
    (exp / "Modelfile").write_text(f"FROM ./{GGUF}\nTEMPLATE x\n")
    import export_assistant_gguf as ex

    record = {
        "ollama_name": "hopefx-assistant",
        "run_dir": str(run),
        "files": {GGUF: _sha(exp / GGUF), "Modelfile": _sha(exp / "Modelfile")},
        "training_data": ex.training_data_record(run),
    }
    (exp / "export.json").write_text(json.dumps(record))
    return exp


class FakeApi:
    def __init__(self, *, private=True, private_after=True, fail_info=False, remote_sha=None, gguf_sha=None):
        self.private, self.private_after, self.fail_info = private, private_after, fail_info
        self.commits: list[dict] = []
        self.remote_sha, self.gguf_sha = remote_sha, gguf_sha

    def model_info(self, repo_id):
        if self.fail_info:
            raise RuntimeError(f"404 for {repo_id} with token {TOKEN}")
        return SimpleNamespace(private=self.private if not self.commits else self.private_after)

    def create_commit(self, **kw):
        self.commits.append(kw)
        return SimpleNamespace(oid="a" * 40)

    def get_paths_info(self, repo_id, paths, revision, repo_type):
        return [SimpleNamespace(lfs=SimpleNamespace(sha256=self.remote_sha or self.gguf_sha))]


def _upload(exp, approval, api=None, *, execute=True, env=None, created=None):
    created = created if created is not None else []

    def factory(token):
        created.append(token)
        return api

    return pub.upload(
        exp, REPO_ID, approval, execute=execute, env={pub.TOKEN_ENV: TOKEN} if env is None else env,
        api_factory=factory, add_op=lambda path, local: (path, str(local)), now=NOW,
    )  # fmt: skip


@pytest.fixture()
def clean_export(tmp_path):
    return _make_run(tmp_path, boundary_clean=True)


def _statement(exp):
    rec = json.loads((exp / "export.json").read_text())
    return pub.expected_approval(REPO_ID, rec["files"][GGUF], NOW.date())


def test_dry_run_checks_everything_and_touches_no_api(clean_export):
    created: list = []
    out = _upload(clean_export, None, execute=False, created=created)
    assert out["status"] == "DRY_RUN" and created == []
    assert out["approval_statement"] == _statement(clean_export)
    assert out["would_upload"] == [GGUF, "Modelfile", pub.RELEASE_NAME]


@pytest.mark.parametrize("approval", [None, "", "yes", "APPROVE UPLOAD other/repo 000000000000 2026-12-18"])
def test_execute_without_the_exact_approval_is_refused_before_any_api(clean_export, approval):
    created: list = []
    with pytest.raises(pub.Refused, match="approval"):
        _upload(clean_export, approval, FakeApi(), created=created)
    assert created == []


def test_an_approval_from_another_day_is_refused(clean_export):
    stale = _statement(clean_export).replace("2026-12-18", "2026-12-17")
    with pytest.raises(pub.Refused):
        _upload(clean_export, stale, FakeApi())


def test_a_model_trained_on_standard_data_is_refused_even_with_approval(tmp_path):
    exp = _make_run(tmp_path, boundary_clean=False)
    api, created = FakeApi(), []
    with pytest.raises(pub.Refused, match="boundary-clean"):
        _upload(exp, _statement(exp), api, created=created)
    assert created == [] and api.commits == []


def test_training_data_edited_after_export_is_refused(clean_export):
    run = Path(json.loads((clean_export / "export.json").read_text())["run_dir"])
    train = run / "data" / "train.jsonl"
    train.write_text(train.read_text() + json.dumps({"kind": "trades", "messages": []}) + "\n")
    with pytest.raises(pub.Refused):
        _upload(clean_export, _statement(clean_export), FakeApi())


def test_a_public_repo_is_refused_and_nothing_is_committed(clean_export):
    api = FakeApi(private=False)
    with pytest.raises(pub.Refused, match="not private"):
        _upload(clean_export, _statement(clean_export), api)
    assert api.commits == []


def test_an_unreadable_repo_is_refused_without_leaking_the_token(clean_export):
    with pytest.raises(pub.Refused) as exc:
        _upload(clean_export, _statement(clean_export), FakeApi(fail_info=True))
    assert TOKEN not in str(exc.value)


def test_no_token_is_refused(clean_export):
    with pytest.raises(pub.Refused, match="token"):
        _upload(clean_export, _statement(clean_export), FakeApi(), env={})


def test_an_approved_upload_commits_exactly_three_files_and_records_the_pin(clean_export):
    gguf_sha = _sha(clean_export / GGUF)
    api = FakeApi(gguf_sha=gguf_sha)
    out = _upload(clean_export, _statement(clean_export), api)
    assert out["status"] == "UPLOADED" and out["revision"] == "a" * 40
    (commit,) = api.commits
    assert [op[0] for op in commit["operations"]] == [GGUF, "Modelfile", pub.RELEASE_NAME]
    release = json.loads((clean_export / pub.RELEASE_NAME).read_text())
    assert release["training_data"]["boundary_clean"] is True
    pin = out["server_pin"]
    assert pin["HOPEFX_ASSISTANT_GGUF_SHA256"] == gguf_sha and pin["HOPEFX_ASSISTANT_HF_REVISION"] == "a" * 40
    assert TOKEN not in json.dumps(out) and TOKEN not in (clean_export / "upload_record.json").read_text()
    with pytest.raises(pub.Refused, match="already uploaded"):
        _upload(clean_export, _statement(clean_export), FakeApi(gguf_sha=gguf_sha))


def test_a_hub_sha_mismatch_fails_and_redacts_the_token(clean_export):
    with pytest.raises(RuntimeError) as exc:
        _upload(clean_export, _statement(clean_export), FakeApi(remote_sha="b" * 64))
    assert "sha256" in str(exc.value) and TOKEN not in str(exc.value)
    assert not (clean_export / "upload_record.json").exists()


def test_a_repo_made_public_during_the_upload_fails(clean_export):
    with pytest.raises(RuntimeError, match="no longer private"):
        _upload(
            clean_export, _statement(clean_export), FakeApi(private_after=False, gguf_sha=_sha(clean_export / GGUF))
        )


@pytest.mark.parametrize("bare", ["hopefx-assistant", "hopefx_assistant"])
def test_a_bare_repo_name_is_refused_and_names_the_owner_part(clean_export, bare):
    created: list = []
    with pytest.raises(pub.Refused, match=r"OWNER/hopefx-assistant") as exc:
        pub.upload(clean_export, bare, None, env={}, now=NOW, api_factory=lambda t: created.append(t))
    assert "no owner" in str(exc.value) and created == []


def test_main_refuses_a_bare_repo_name_with_exit_code_2(clean_export, capsys):
    rc = pub.main(["--export-dir", str(clean_export), "--repo-id", "hopefx-assistant"])
    assert rc == 2
    assert "OWNER/hopefx-assistant" in capsys.readouterr().err
