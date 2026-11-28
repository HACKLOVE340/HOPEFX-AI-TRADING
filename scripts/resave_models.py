#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
scripts/resave_models.py
========================
Re-saves all .pkl model files using joblib with compress=3 so they load
correctly across Python 3.10 / 3.11 / 3.12 without pickle protocol errors.

Run this INSIDE the Docker container (Python 3.10) after any Python upgrade:

    docker compose run --rm app python scripts/resave_models.py

What it does
------------
1. Loads each .pkl in ml/saved_models/ using joblib.
2. Re-saves it in-place with joblib (compress=3, protocol=4).
3. Merges the re-saved digests INTO ml/saved_models/model_checksums.json.

Step 3 is a merge, deliberately. The manifest is read first and only the rows for
files this run actually re-saved are updated; every other entry is preserved, including
entries for `.pt`/`.onnx` artifacts this script never touches and for a `.pkl` it could
not load. Rebuilding the file from the directory instead would delete provenance for
everything absent — and `ml/__init__.py` names this script as the remediation for a model
that will not load, so an operator following that instruction would destroy the record
for every model that was fine.

If a file cannot be loaded (e.g. already corrupt), it is skipped with a warning — the
original file is left untouched, and so is its manifest row. A digest that changes is
logged with both the old and the new value rather than swapped in silently:
`docs/ai/MASTER_OUTSTANDING.md` is explicit that re-recording a mismatch destroys the
only evidence that the two disagreed.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
log = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).parent.parent / "ml" / "saved_models"
CHECKSUM_FILE = MODEL_DIR / "model_checksums.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resave_all() -> int:
    try:
        joblib = importlib.import_module("joblib")
    except ImportError:
        log.error("joblib not installed — run: pip install joblib")
        return 1

    pkls = sorted(MODEL_DIR.glob("*.pkl"))
    if not pkls:
        log.warning("No .pkl files found in %s", MODEL_DIR)
        return 0

    log.info("Python %s | joblib %s", sys.version.split()[0], joblib.__version__)
    log.info("Found %d model files in %s", len(pkls), MODEL_DIR)

    # Merge into the committed manifest; never rebuild it from this run's findings.
    #
    # This used to start from `{}` and `write_text(json.dumps(checksums))`, so the
    # manifest ended up describing exactly the `.pkl` files this pass re-saved and
    # nothing else. Two losses followed, both silent:
    #
    # * every non-`.pkl` artifact vanished — `lstm_signal.pt` is the example on this
    #   tree, and `ml/model_artifact_integrity.verify_artifact()` has no entry to
    #   compare a deleted record against, so the load fails on "no matching SHA-256"
    #   and reads as corruption;
    # * a `.pkl` that could not be loaded was `continue`d, so its OLD digest was
    #   dropped along with the evidence that the artifact ever had a recorded value.
    #
    # That second one is the reason this file cannot be allowed to recompute digests
    # eagerly: `docs/ai/MASTER_OUTSTANDING.md` records that re-recording a mismatched
    # digest destroys the only evidence that the two disagreed. A manifest that is
    # rebuilt from the directory is the same destruction, done to every other row at
    # once. And `ml/__init__.py` prints this script as the remediation for a model
    # that will not load — i.e. an operator following the instructions in a failure
    # would have been told to destroy the provenance of every model on the box.
    #
    # So: read what is there, touch only the entries this run genuinely re-saved, and
    # keep every other row even if its file is gone (a missing file must fail closed
    # on the *file*, not on the absence of a record).
    checksums: dict[str, str] = {}
    if CHECKSUM_FILE.exists():
        try:
            existing = json.loads(CHECKSUM_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.error("Existing manifest %s is unreadable (%s) — refusing to overwrite it", CHECKSUM_FILE, exc)
            return 1
        if isinstance(existing, dict):
            checksums.update({k: v for k, v in existing.items() if isinstance(k, str) and isinstance(v, str)})
        else:
            log.error("Existing manifest %s is not a JSON object — refusing to overwrite it", CHECKSUM_FILE)
            return 1

    errors = 0
    resaved: set[str] = set()

    for pkl in pkls:
        log.info("Processing %s ...", pkl.name)
        try:
            model = joblib.load(pkl)  # nosec B301 - pkl iterates ml/saved_models directory
        except Exception as exc:
            log.warning("  SKIP — cannot load %s: %s", pkl.name, exc)
            errors += 1
            continue

        try:
            joblib.dump(model, pkl, compress=3, protocol=4)
            digest = sha256(pkl)
            previous = checksums.get(pkl.name)
            checksums[pkl.name] = digest
            resaved.add(pkl.name)
            if previous and previous != digest:
                # The whole point of the record: say so loudly instead of replacing it.
                log.warning(
                    "  digest CHANGED for %s: recorded %s, recomputed %s — the manifest "
                    "row above is the pre-resave value and this run is what overwrote it",
                    pkl.name,
                    previous[:16],
                    digest[:16],
                )
            log.info("  OK — re-saved  sha256=%s", digest[:16] + "...")
        except Exception as exc:
            log.error("  FAIL — could not re-save %s: %s", pkl.name, exc)
            errors += 1

    # Update checksum registry
    if not resaved:
        log.warning("Nothing was re-saved — the manifest is left exactly as it was")
        return 1 if errors else 0
    vanished = sorted(name for name in checksums if not (MODEL_DIR / name).exists())
    for name in vanished:
        log.warning(
            "  %s is listed in the manifest but absent from %s — the record is KEPT, so "
            "the loader still refuses it as a missing artifact rather than as an "
            "unproven one",
            name,
            MODEL_DIR,
        )
    try:
        CHECKSUM_FILE.write_text(json.dumps(checksums, indent=2, sort_keys=True))
        log.info(
            "Checksums updated → %s (%d entries, %d re-saved this run)",
            CHECKSUM_FILE,
            len(checksums),
            len(resaved),
        )
    except Exception as exc:
        log.warning("Could not write checksums: %s", exc)

    if errors:
        log.warning("%d file(s) could not be processed — retrain required.", errors)
        log.warning("  docker compose run --rm app python ml/train_advanced.py --years 50 --oos-years 3")
    else:
        log.info("All models re-saved successfully. Restart the app to reload.")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(resave_all())
