#!/usr/bin/env python3
"""Print a safe read-only capability readiness explanation as JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.capabilities.reference import build_reference_broker


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter_id")
    args = parser.parse_args()

    view = build_reference_broker().status_view(args.adapter_id)
    print(json.dumps(view.to_dict(), sort_keys=True))
    return 0 if view.reason_code != "unknown_adapter" else 2


if __name__ == "__main__":
    raise SystemExit(main())
