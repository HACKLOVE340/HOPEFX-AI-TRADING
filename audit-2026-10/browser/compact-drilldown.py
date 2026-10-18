#!/usr/bin/env python3
"""Turn a full drill-down census into the artifact the audit can commit.

The raw census of the whole application is ~900 KB, which is over the
repository's large-file ceiling and mostly repetition: every click's DOM
snapshot, in full, for 350 clicks. What the next reader needs is smaller and
harder to misread:

  * one row per route with its six bucket counts, so a route that regressed is
    visible without opening anything;
  * the *whole* list of undeclared departures and dead controls, with the label
    and the destination, because those are the two things somebody must fix;
  * the combined totals and the instrument's own settings.

Nothing is dropped that a finding would cite, and nothing is copied that only
the probe can interpret. `score-drilldown.py` remains the scorer; this file only
compacts its input's classification into a document-sized record.

Usage::

    python audit-2026-10/browser/compact-drilldown.py <artifact.json> <out.json>
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def _score_module():
    """Load `score-drilldown.py` — a hyphenated filename is not importable by name."""
    path = Path(__file__).resolve().parent / "score-drilldown.py"
    spec = importlib.util.spec_from_file_location("score_drilldown", path)
    if spec is None or spec.loader is None:  # pragma: no cover — the file is in-tree
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_scorer = _score_module()
BUCKETS = _scorer.BUCKETS
classify = _scorer.classify
classify_text_only = _scorer.classify_text_only


def compact(source: Path) -> dict:
    document = json.loads(source.read_text(encoding="utf-8"))
    pages = document.get("pages") or []
    totals = dict.fromkeys(BUCKETS, 0)
    strict = dict.fromkeys(BUCKETS, 0)
    # A dead control is one that produced nothing visible. Two kinds hide in
    # that: a control that did nothing at all, and one that asked the server and
    # had not shown the answer by the time the probe looked (the wait is ~2.5 s;
    # a model call can run for 120 s). The bucket stays as the standard defines
    # it — this split is reported beside it, never used to re-score.
    dead_with_request = 0
    rows: list[dict] = []
    undeclared: list[dict] = []
    dead: list[dict] = []

    for page in pages:
        counts = dict.fromkeys(BUCKETS, 0)
        for click in page.get("clicks") or []:
            if not isinstance(click, dict):
                continue
            bucket = classify(click, page)
            counts[bucket] += 1
            strict[classify_text_only(click, page)] += 1
            if bucket == "away_undeclared":
                undeclared.append(
                    {
                        "route": page.get("route"),
                        "label": click.get("clicked_label"),
                        "tag": click.get("tag"),
                        "to": click.get("to_path"),
                    }
                )
            elif bucket == "dead":
                asked = click.get("reqs_are_idle_only") is False
                if asked:
                    dead_with_request += 1
                dead.append(
                    {
                        "route": page.get("route"),
                        "label": click.get("clicked_label"),
                        "tag": click.get("tag"),
                        "asked_the_server": asked,
                    }
                )
        for key, value in counts.items():
            totals[key] += value
        rows.append(
            {
                "route": page.get("route"),
                "clicks": sum(counts.values()),
                **{key: counts[key] for key in BUCKETS},
            }
        )

    return {
        "source": source.name,
        "role": document.get("role"),
        "when": document.get("startedAt"),
        "routes": len(pages),
        "clicks": sum(totals.values()),
        "totals": totals,
        "text_only_totals": strict,
        "undeclared": undeclared,
        "dead": dead,
        "dead_with_request": dead_with_request,
        "per_route": rows,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    source, out = Path(argv[1]), Path(argv[2])
    payload = compact(source)
    out.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    t = payload["totals"]
    print(
        f"{out}: {payload['routes']} routes · {payload['clicks']} clicks · "
        f"undeclared {t['away_undeclared']} · dead {t['dead']} "
        f"({payload['dead_with_request']} had asked the server) · "
        f"in place {t['in_place_answer']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
