"""Human reply-gap reference from a LOCAL copy of the CANDOR corpus (R-97).

Terms read 2026-11-30: CANDOR Corpus License v2.2 (huggingface.co/datasets/
betterup/candor-tabular). Clause 4(d) allows evaluating any model on the corpus
and reporting the results; clause 3(b)(iii) allows sharing aggregate statistics
that reproduce no corpus content and identify no participant; clause 3(a) forbids
redistribution. So:

* the corpus is never in this repository: a root inside the repository is refused;
* per-turn gaps stay in memory and are handed only to
  ``ai.evals.turn_timing.evaluate_turn_timing``;
* :func:`summarise` returns aggregate quantiles and counts only.

Access is gated: request it on Hugging Face, download it outside the repository,
and pass that directory. Absent, the result is UNMEASURED with those instructions.

Pointing it at a local download
-------------------------------
1. Once Hugging Face grants access, authenticate on the machine that will hold
   the copy (``hf auth login``, or ``HF_TOKEN`` in that shell). The token goes
   to the Hugging Face client only: never into this repository, ``.env``, a
   commit or a chat.
2. Download to a directory OUTSIDE the checkout, for example::

       hf download betterup/candor-tabular --repo-type dataset \
           --local-dir ~/data/candor-tabular

   If what arrives is archived, extract it there. Only files named
   ``transcript_audiophile.csv`` are read, found recursively under the
   directory, and each must have ``speaker``, ``start`` and ``stop`` columns
   (seconds); anything else is ignored, and a missing column raises
   :class:`CandorSchemaError` naming the file.
3. Pass that directory as a ``Path``, with ``~`` already expanded (this module
   does not expand it; an unexpanded path reads as absent -> UNMEASURED)::

       python -c "from pathlib import Path; from ai.evals.candor_reference import summarise; \
       print(summarise(Path('~/data/candor-tabular').expanduser()))"

   ``summarise`` returns aggregates only. ``reference_gaps_ms(root)`` returns
   the per-turn gaps in memory for ``ai.evals.turn_timing.evaluate_turn_timing``;
   do not write them to disk inside the repository.

A directory inside the repository is refused with :class:`CandorLocationError`,
including a symlink that resolves there. No environment variable or default
path is read: the caller always names the directory.

A gap is a floor transfer: the next utterance is by a different speaker, and the
gap is its start minus the previous utterance's stop, in ms (negative = overlap).
Utterances by the same speaker are not floor transfers.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ai.evals.turn_timing import _quantile

REPO_ROOT = Path(__file__).resolve().parents[2]
ACCESS = (
    "request access at https://huggingface.co/datasets/betterup/candor-tabular "
    "(CANDOR Corpus License v2.2), download it OUTSIDE this repository, and pass "
    "that directory"
)
TRANSCRIPT_GLOB = "transcript_audiophile.csv"
COLUMNS = ("speaker", "start", "stop")


class CandorSchemaError(ValueError):
    """A transcript does not carry the expected columns."""


class CandorLocationError(ValueError):
    """The corpus root is inside the repository, which the licence forbids."""


def _check_location(root: Path) -> Path:
    r = root.resolve()
    if r == REPO_ROOT or REPO_ROOT in r.parents:
        raise CandorLocationError(f"CANDOR must not live inside the repository ({r}); keep it outside git")
    return r


def _transcripts(root: Path) -> list[Path]:
    return sorted(root.rglob(TRANSCRIPT_GLOB))


def _gaps(rows: Iterable[dict[str, str]], path: Path) -> list[float]:
    out: list[float] = []
    prev: tuple[str, float] | None = None
    for row in rows:
        missing = [c for c in COLUMNS if c not in row]
        if missing:
            raise CandorSchemaError(f"{path}: missing {missing}; columns found: {sorted(row)}")
        speaker, start, stop = row["speaker"], float(row["start"]), float(row["stop"])
        if prev is not None and speaker != prev[0]:
            out.append(round((start - prev[1]) * 1000.0, 6))
        prev = (speaker, stop)
    return out


def _read(path: Path) -> tuple[list[float], int]:
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        missing = [c for c in COLUMNS if c not in header]
        if missing:
            raise CandorSchemaError(f"{path}: missing {missing}; columns found: {sorted(header)}")
        return _gaps(reader, path), 1


def reference_gaps_ms(root: Path) -> list[float]:
    """Floor-transfer gaps (ms) over every transcript under ``root``. In memory only."""
    r = _check_location(Path(root))
    gaps: list[float] = []
    for path in _transcripts(r):
        g, _ = _read(path)
        gaps.extend(g)
    return gaps


def summarise(root: Path) -> dict[str, Any]:
    """Aggregate statistics only (licence clause 3(b)(iii))."""
    r = Path(root)
    if not r.exists() or not _transcripts(_check_location(r)):
        return {"status": "UNMEASURED", "reason": f"no CANDOR transcripts under {r}: {ACCESS}", "n": 0}
    files = _transcripts(_check_location(r))
    gaps = reference_gaps_ms(r)
    if not gaps:
        return {"status": "UNMEASURED", "reason": "transcripts contain no floor transfers", "n": 0}
    qs = {"p10": 0.10, "p25": 0.25, "p50": 0.50, "p75": 0.75, "p90": 0.90}
    return {
        "status": "MEASURED",
        "n": len(gaps),
        "conversations": len(files),
        "overlap_share": sum(1 for g in gaps if g < 0) / len(gaps),
        "quantiles_ms": {k: _quantile(gaps, q) for k, q in qs.items()},
        "licence": "CANDOR Corpus License v2.2; aggregates only",
    }
