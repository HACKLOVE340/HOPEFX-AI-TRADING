#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Push one exported HOPEFX assistant GGUF to the owner's PRIVATE Hugging Face model repo.

Owner rule 63.7: "Nothing leaves our boundary and nothing is paid for — no uploads, HF Jobs,
Spaces or endpoints — without the owner's approval for that run. Trading data, user data,
credentials, Dukascopy and CANDOR never go to an HF bucket." Directive 71: each upload needs
its own per-run approval. So this script uploads NOTHING by default, and refuses unless every
check below passes, in this order:

1. the export folder is whole: ``export.json``, the GGUF (magic header and sha256 as
   recorded), the ``Modelfile`` (sha256 as recorded, ``FROM`` names that GGUF), and it was
   not uploaded before (one approval, one upload);
2. ``--approval`` is the exact statement for THIS file on THIS day:
   ``APPROVE UPLOAD <repo id> <first 12 hex of the GGUF sha256> <YYYY-MM-DD, UTC>``.
   The owner types it in the run; a statement for another file, repo or day is refused;
3. the model was trained on boundary-clean data: the run's ``data/data_manifest.json`` is
   the one recorded at export time, it was built with ``--boundary-clean``, its attestation
   hash, data-file hashes and a fresh rescan of every record pass
   (``build_assistant_sft_data.verify_boundary_manifest``), the training copy
   ``train.jsonl`` is the attested one, and the run's ``summary.json`` says TRAINED with the
   same attestation. A model trained on trade records can never take this route;
4. without ``--execute`` it stops here (a dry run: no network) and prints the statement
   the owner would type; with ``--execute`` a missing or wrong statement is refused
   before anything else (step 2);
5. the token comes from the environment variable ``HOPEFX_HF_ASSISTANT_WRITE_TOKEN`` or, in
   Colab, the secret of that name (read by this script, only after steps 1-4); it is never
   printed, and it is redacted from any error;
6. the repo must already exist and be PRIVATE (``model_info(...).private is True``). This
   script never creates a repo or changes its visibility;
7. one commit adds exactly three files: the GGUF, the ``Modelfile`` and
   ``hopefx_release.json`` (hashes, base model, approval, boundary attestation). No training
   data, no adapter, no run folder. The repo is checked private again afterwards, and the
   GGUF's sha256 on the Hub is compared with the local one;
8. ``upload_record.json`` is written in the export folder and the pin the server needs
   (repo, commit, file, sha256, size) is printed for the VPS ``.env``.

Exit 0 uploaded (or dry run passed), 1 failed, 2 refused.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from build_assistant_sft_data import attestation_hash, verify_boundary_manifest

TOKEN_ENV = "HOPEFX_HF_ASSISTANT_WRITE_TOKEN"  # noqa: S105 - the variable NAME, not a token
RELEASE_NAME = "hopefx_release.json"
DEFAULT_REPO_NAME = "hopefx-assistant"  # the owner's chosen repo NAME; the OWNER part is his username
_REPO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
_GGUF_NAME = re.compile(r"[A-Za-z0-9._-]+\.gguf")


class Refused(Exception):
    """A precondition failed; nothing left the machine."""


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_approval(repo_id: str, gguf_sha256: str, today: dt.date) -> str:
    return f"APPROVE UPLOAD {repo_id} {gguf_sha256[:12]} {today.isoformat()}"


def check_approval(approval: str | None, repo_id: str, gguf_sha256: str, today: dt.date) -> str:
    want = expected_approval(repo_id, gguf_sha256, today)
    if not approval or not approval.strip():
        raise Refused(f"no per-run approval (directive 71). To upload this file today the owner types: {want}")
    if approval.strip() != want:
        raise Refused(f"the approval is not for this file, repo and day. It must read exactly: {want}")
    return want


def check_export(export_dir: Path) -> dict[str, Any]:
    """The export folder's record, with every file checked against it."""
    rec_path = export_dir / "export.json"
    if not rec_path.is_file():
        raise Refused(f"no export.json in {export_dir}: run scripts/export_assistant_gguf.py first")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    files = rec.get("files") or {}
    ggufs = [n for n in files if n.endswith(".gguf")]
    if len(ggufs) != 1 or not _GGUF_NAME.fullmatch(ggufs[0]) or "Modelfile" not in files:
        raise Refused("export.json must list exactly one plain-named .gguf and a Modelfile")
    gguf = export_dir / ggufs[0]
    for name in (ggufs[0], "Modelfile"):
        if not (export_dir / name).is_file():
            raise Refused(f"{name} is missing from {export_dir}")
    with gguf.open("rb") as fh:
        if fh.read(4) != b"GGUF":
            raise Refused(f"{gguf.name} has no GGUF magic header")
    for name in (ggufs[0], "Modelfile"):
        if sha256_of(export_dir / name) != files[name]:
            raise Refused(f"{name} sha256 differs from export.json: the file changed after export")
    first = (export_dir / "Modelfile").read_text(encoding="utf-8").splitlines()[:1]
    if first != [f"FROM ./{ggufs[0]}"]:
        raise Refused(f"the Modelfile must start with 'FROM ./{ggufs[0]}'")
    return {"record": rec, "gguf": gguf, "modelfile": export_dir / "Modelfile"}


def check_boundary(rec: dict[str, Any]) -> dict[str, Any]:
    """The model was trained on data that may leave (rule 63.7). Re-verified, never taken on trust."""
    td = rec.get("training_data") or {}
    if td.get("boundary_clean") is not True:
        raise Refused(
            "this model was not trained on boundary-clean data (rule 63.7): train it with "
            "colab_finetune_assistant.py --boundary-clean, which leaves out trade records and HF rows"
        )
    run_dir = Path(str(rec.get("run_dir") or ""))
    data_dir = run_dir / "data"
    mpath = data_dir / "data_manifest.json"
    if not mpath.is_file():
        raise Refused(f"the run's data manifest {mpath} is not reachable; mount the run folder first")
    if sha256_of(mpath) != td.get("manifest_sha256"):
        raise Refused("the run's data manifest is not the one recorded at export time")
    problems = verify_boundary_manifest(data_dir)
    if problems:
        raise Refused("the training data is not boundary-clean: " + "; ".join(problems))
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    block = manifest["boundary"]
    if (
        td.get("attestation_sha256") != block["attestation_sha256"]
        or attestation_hash(block) != block["attestation_sha256"]
    ):
        raise Refused("the boundary attestation differs between the export record and the data manifest")
    copy = run_dir / "train.jsonl"
    if not copy.is_file() or sha256_of(copy) != manifest["files"]["train"]["sha256"]:
        raise Refused("the run's train.jsonl is not the attested training file")
    spath = run_dir / "summary.json"
    summary = json.loads(spath.read_text(encoding="utf-8")) if spath.is_file() else {}
    if str(summary.get("status", "")).upper() != "TRAINED":
        raise Refused("the run's summary.json does not say TRAINED")
    s_block = (summary.get("data") or {}).get("boundary") or {}
    if summary.get("boundary_clean") is not True or s_block.get("attestation_sha256") != block["attestation_sha256"]:
        raise Refused("the run's summary.json does not record the same boundary-clean data")
    return block


def release_record(
    ex: dict[str, Any], block: dict[str, Any], approval: str, repo_id: str, now: dt.datetime
) -> dict[str, Any]:
    rec = ex["record"]
    return {
        "schema": 1,
        "ollama_name": rec.get("ollama_name"),
        "repo_id": repo_id,
        "uploaded_at": now.isoformat(),
        "approval": approval,
        "files": {
            ex["gguf"].name: {"sha256": rec["files"][ex["gguf"].name], "size": ex["gguf"].stat().st_size},
            "Modelfile": {"sha256": rec["files"]["Modelfile"], "size": ex["modelfile"].stat().st_size},
        },
        "base_model": rec.get("base_model"),
        "base_revision": rec.get("base_revision"),
        "size": rec.get("size"),
        "quant": rec.get("quant"),
        "llama_cpp": rec.get("llama_cpp"),
        "training_data": {
            "boundary_clean": True,
            "audit_version": block["audit_version"],
            "kinds_used": block["kinds_used"],
            "sources_sha256": block["sources_sha256"],
            "attestation_sha256": block["attestation_sha256"],
            "git_commit": block.get("git_commit"),
        },
        "evaluated": rec.get("evaluated", False),
        "use": "explains the platform only; never feeds signals, orders or risk",
    }


def write_token(env: dict[str, str] | None = None) -> str:
    """The write token: the environment first, then Colab secrets. Never printed or logged.

    Read here, after every local check and the approval have passed, so the notebook itself
    never touches a secret (``tests/unit/test_colab_notebook.py`` holds it to that).
    """
    token = (env if env is not None else os.environ).get(TOKEN_ENV, "").strip()
    if token or env is not None:
        return token
    try:  # pragma: no cover - only inside Colab
        from google.colab import userdata  # type: ignore[import-not-found]

        return (userdata.get(TOKEN_ENV) or "").strip()
    except Exception:  # not in Colab, or the secret is absent or not granted
        return ""


def _redact(text: str, token: str | None) -> str:
    return text.replace(token, "[redacted]") if token else text


def _default_api(token: str) -> Any:  # pragma: no cover - needs huggingface_hub and the network
    from huggingface_hub import HfApi

    return HfApi(token=token)


def _add_op(path_in_repo: str, local: Path) -> Any:  # pragma: no cover - needs huggingface_hub
    from huggingface_hub import CommitOperationAdd

    return CommitOperationAdd(path_in_repo=path_in_repo, path_or_fileobj=str(local))


def repo_is_private(api: Any, repo_id: str) -> bool:
    info = api.model_info(repo_id)
    return getattr(info, "private", None) is True


def upload(
    export_dir: Path,
    repo_id: str,
    approval: str | None,
    *,
    execute: bool = False,
    env: dict[str, str] | None = None,
    api_factory: Callable[[str], Any] | None = None,
    add_op: Callable[[str, Path], Any] | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Run every check, then (only with ``execute``) the one commit. Raises ``Refused``."""
    now = now or dt.datetime.now(dt.UTC)
    if repo_id and "/" not in repo_id:
        raise Refused(
            f"--repo-id {repo_id!r} has no owner: pass OWNER/{DEFAULT_REPO_NAME} with your Hugging Face username "
            "as OWNER (this script never guesses one)"
        )
    if not _REPO_ID.fullmatch(repo_id or ""):
        raise Refused(f"--repo-id must be OWNER/NAME, e.g. OWNER/{DEFAULT_REPO_NAME}")
    if (export_dir / "upload_record.json").exists():
        raise Refused("this export folder was already uploaded; a new upload needs a new export and approval")
    ex = check_export(export_dir)
    gguf_sha = ex["record"]["files"][ex["gguf"].name]
    statement = expected_approval(repo_id, gguf_sha, now.date())
    if execute:
        check_approval(approval, repo_id, gguf_sha, now.date())
    block = check_boundary(ex["record"])
    release = release_record(ex, block, statement, repo_id, now)
    if not execute:
        return {
            "status": "DRY_RUN",
            "would_upload": [ex["gguf"].name, "Modelfile", RELEASE_NAME],
            "approval_statement": statement,
            "approval_matches": bool(approval) and approval.strip() == statement,
            "release": release,
        }
    token = write_token(env)
    if not token:
        raise Refused(f"no write token: set the Colab secret {TOKEN_ENV} (fine-grained, this model repo only)")
    try:
        api = (api_factory or _default_api)(token)
        try:
            private = repo_is_private(api, repo_id)
        except Exception as exc:
            raise Refused(
                f"cannot read {repo_id} ({type(exc).__name__}); create it yourself on the Hub as PRIVATE first"
            ) from None
        if not private:
            raise Refused(f"{repo_id} is not private; nothing was uploaded")
        release_path = export_dir / RELEASE_NAME
        release_path.write_text(json.dumps(release, indent=2) + "\n", encoding="utf-8")
        op = add_op or _add_op
        ops = [op(ex["gguf"].name, ex["gguf"]), op("Modelfile", ex["modelfile"]), op(RELEASE_NAME, release_path)]
        info = api.create_commit(
            repo_id=repo_id, repo_type="model", operations=ops,
            commit_message=f"HOPEFX assistant {ex['gguf'].name} ({statement})",
        )  # fmt: skip
        revision = str(getattr(info, "oid", "") or "")
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise RuntimeError("the Hub returned no commit id")
        if not repo_is_private(api, repo_id):
            raise RuntimeError(f"{repo_id} is no longer private after the upload; make it private on the Hub now")
        remote_sha = None
        for entry in api.get_paths_info(repo_id, [ex["gguf"].name], revision=revision, repo_type="model"):
            lfs = getattr(entry, "lfs", None)
            remote_sha = getattr(lfs, "sha256", None) if lfs is not None else None
        if remote_sha is not None and remote_sha != gguf_sha:
            raise RuntimeError(f"the Hub reports sha256 {remote_sha} for the GGUF, not {gguf_sha}")
    except Refused:
        raise
    except Exception as exc:
        raise RuntimeError(_redact(f"upload failed: {exc!r}", token)) from None
    record = {
        "status": "UPLOADED",
        "repo_id": repo_id,
        "revision": revision,
        "remote_sha256_confirmed": remote_sha is not None,
        "release": release,
        "server_pin": server_pin(repo_id, revision, ex["gguf"].name, release["files"]),
    }
    (export_dir / "upload_record.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def server_pin(repo_id: str, revision: str, gguf_name: str, files: dict[str, Any]) -> dict[str, str]:
    """The lines for the VPS .env that ``scripts/fetch_assistant_gguf.py --private-hf`` reads."""
    return {
        "HOPEFX_ASSISTANT_HF_REPO": repo_id,
        "HOPEFX_ASSISTANT_HF_REVISION": revision,
        "HOPEFX_ASSISTANT_GGUF_FILE": gguf_name,
        "HOPEFX_ASSISTANT_GGUF_SHA256": files[gguf_name]["sha256"],
        "HOPEFX_ASSISTANT_GGUF_SIZE": str(files[gguf_name]["size"]),
        "HOPEFX_ASSISTANT_MODELFILE_SHA256": files["Modelfile"]["sha256"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--export-dir", type=Path, required=True, help="the gguf-<quant>-<stamp> folder from the export")
    ap.add_argument(
        "--repo-id", required=True, help=f"OWNER/NAME of the owner's private model repo, e.g. OWNER/{DEFAULT_REPO_NAME}"
    )
    ap.add_argument("--approval", default=None, help="the owner's statement for this run (see the docstring)")
    ap.add_argument("--execute", action="store_true", help="actually upload; without it only the checks run")
    args = ap.parse_args(argv)
    try:
        out = upload(args.export_dir, args.repo_id, args.approval, execute=args.execute)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    if out["status"] == "DRY_RUN":
        print("dry run: every local check passed (boundary-clean data verified); nothing was uploaded.")
        print("would upload: " + ", ".join(out["would_upload"]) + f" to {args.repo_id} (checked private first)")
        print("To approve this upload, the owner types exactly (valid today, UTC, for this file only):")
        print(f"  {out['approval_statement']}")
        print("approval given matches" if out["approval_matches"] else "no matching approval given yet")
        return 0
    print(f"uploaded to {out['repo_id']} at commit {out['revision']} (private, checked before and after)")
    print("Pin for the VPS .env (then: python scripts/fetch_assistant_gguf.py --private-hf):")
    for k, v in out["server_pin"].items():
        print(f"{k}={v}")
    print("and the read token as a server secret: HOPEFX_ASSISTANT_HF_TOKEN (fine-grained, read, this repo only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
