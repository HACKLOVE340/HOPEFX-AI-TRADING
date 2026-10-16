"""Drive the real health router + the real startup gate, in both code states.

No import of the new symbol, so it runs identically against the pre-repair tree
and the repaired one — which is the point: the same probe, the same gate, and
only the answer changes.
"""

from __future__ import annotations

import os

os.environ["STARTUP_GATE"] = "true"

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import health as health_module
from api.health import ComponentStatus, router as health_router
from core.app_state import app_state as real_app_state
from core.middleware import setup_startup_gate

CHECKS = (
    "_check_redis",
    "_check_token_revocation",
    "_check_database",
    "_check_kill_switch",
    "_check_ml_model",
    "_check_orchestrator",
    "_check_broker",
    "_check_db_migrations",
    "_check_price_engine",
    "_check_brain",
    "_check_master_control",
    "_check_db_pool",
)


def _healthy(name: str):
    async def _check() -> ComponentStatus:
        return ComponentStatus(name=name, status="healthy", critical=True, detail="stub")

    return _check


for attribute in CHECKS:
    setattr(health_module, attribute, _healthy(attribute.removeprefix("_check_")))

app = FastAPI()


@app.get("/api/positions")
async def positions():
    return {"positions": []}


app.include_router(health_router)
setup_startup_gate(app)
real_app_state.initialized = False
app.state.app_state = real_app_state

client = TestClient(app, raise_server_exceptions=False)
probe = client.get("/api/health/ready")
gated = client.get("/api/positions")
body = probe.json()
print(f"probe  -> {probe.status_code}  ready={body.get('ready')}  failed_critical={body.get('failed_critical')}")
print(f"gated  -> {gated.status_code}  (/api/positions, the route the gate owns)")
if probe.status_code == 200 and body.get("ready") is True and gated.status_code == 503:
    print("VERDICT: DISAGREEMENT — the probe is green while the gate refuses traffic")
else:
    print("VERDICT: agreement — the probe reports the same state the gate enforces")
