"""``GET /admin/redteam/observability`` does not report "0 open findings" when it could not read them.

Before: if ``RedTeamCampaign().all_findings()`` raised, the summary was
``{"total_findings": 0, "open_findings": 0, "closed_findings": 0}`` — a clean
security record shaped exactly like a measured one, and ``overall_status``
could still read ``"healthy"``.

After: the three counts are ``None``, ``reason`` names the failure, and the
overall status is ``"degraded"``.
"""

from __future__ import annotations

import pytest

from api import admin
from api.auth import TokenPayload

SUPER = TokenPayload(sub="super-test", role="superadmin")


def test_unreadable_findings_are_none_and_degrade_the_status(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai.redteam import campaign

    class Broken:
        def all_findings(self):
            raise RuntimeError("findings store unreadable")

    monkeypatch.setattr(campaign, "RedTeamCampaign", Broken)
    out = admin.get_redteam_observability(user=SUPER)

    f = out["findings"]
    assert f["total_findings"] is None
    assert f["open_findings"] is None
    assert f["closed_findings"] is None
    assert "RuntimeError" in f["reason"]
    assert out["overall_status"] == "degraded"
