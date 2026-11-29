# Assurance registers

The generated documents for the master testing, QA, security-assurance and production-readiness
programme. Regenerate all of them with:

```bash
.venv/bin/python scripts/audit_route_truthfulness.py --write artifacts/route_truthfulness_sweep.json
.venv/bin/python scripts/audit_test_quality.py --write artifacts/test_quality_audit.json
APP_ENV=test .venv/bin/python scripts/requirements_traceability.py --generate
APP_ENV=test .venv/bin/python scripts/correction_register.py --write
APP_ENV=test .venv/bin/python scripts/correction_register.py --check
APP_ENV=test .venv/bin/python scripts/ci/gate_sweep.py
.venv/bin/python scripts/ci/assurance_report.py --write
```

| document | what it answers |
|---|---|
| `PHASE0_BASELINE.md` | what the branch and environment actually were when the numbers were taken |
| `MASTER_TESTING_INVENTORY.md` | which testing disciplines apply, and what proves each |
| `MISSING_TEST_REGISTER.md` | what is not tested at all |
| `WEAK_TEST_REGISTER.md` | what is tested without asserting anything |
| `ROUTE_TRUTHFULNESS.md` | which routes report an outcome they did not verify |
| `PRODUCTION_READINESS_EVIDENCE_MATRIX.md` | G0–G14, with the command behind each status |
| `GO_NOGO_ASSESSMENT.md` | the verdict, its reasons, and what unblocks it |

Catalogue rows on this branch: PROVEN 65 · PARTIAL 174 · BLOCKED 23 · NOT RUN 168 · N/A 14.

Two rules govern everything in this directory. A status may not be raised on a plan, a
document or a count of tests — only on a command that ran. And a gate that cannot be measured
is written as BLOCKED with its dependency named, never as PASS with an asterisk.

