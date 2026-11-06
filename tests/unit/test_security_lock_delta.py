"""Only approved resolved security pins change; numerical pins and OS policy stay intact."""

from __future__ import annotations

import pytest

from scripts.refresh_security_lock import UnsafeDelta, merge_resolved_delta

OLD = '# generated\nnumpy==2.5.3\noauthlib==3.3.1\nhdwallet==3.6.1; sys_platform != "win32"\n'
RESOLVED = "numpy==2.5.3\noauthlib==4.0.0\nhdwallet==3.6.1\n"


def test_the_approved_delta_preserves_comments_markers_and_other_pins():
    assert merge_resolved_delta(OLD, RESOLVED, {"oauthlib"}) == OLD.replace("oauthlib==3.3.1", "oauthlib==4.0.0")


@pytest.mark.parametrize(
    "candidate",
    [
        RESOLVED.replace("numpy==2.5.3", "numpy==2.4.6"),
        RESOLVED.replace("oauthlib==4.0.0", "oauthlib==3.2.0"),
        RESOLVED.replace("numpy==2.5.3\n", ""),
        RESOLVED + "new-package==1.0\n",
        RESOLVED + "oauthlib==4.0.0\n",
        RESOLVED.replace("oauthlib==4.0.0", "oauthlib>=4"),
    ],
)
def test_unrelated_downgraded_missing_added_or_ambiguous_pins_are_refused(candidate):
    with pytest.raises(UnsafeDelta):
        merge_resolved_delta(OLD, candidate, {"oauthlib"})


def test_unapproved_or_empty_target_sets_are_refused():
    for approved in (set(), {"unknown"}):
        with pytest.raises(UnsafeDelta):
            merge_resolved_delta(OLD, RESOLVED, approved)
