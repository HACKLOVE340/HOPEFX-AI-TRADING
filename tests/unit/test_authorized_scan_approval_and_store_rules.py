"""Behavioural rules of the scan approvals and the JSON scan store (development backend)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from security.authorized_scan import approvals as ap
from security.authorized_scan import store as st
from security.authorized_scan.store import ScanStore, ScanStoreCorrupt

pytestmark = pytest.mark.unit


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    return ScanStore(tmp_path / "state")


def _approved(store, requester="alice", approver="bob"):
    rec = ap.request_approval(store, host="h.example", checks=["tls"], requester=requester)
    return ap.approve(store, rec["id"], approver)


# --- approvals -------------------------------------------------------------


def test_request_clamps_ttl_between_a_minute_and_a_day(store):
    short = ap.request_approval(store, host="h", checks=[], requester="a", ttl_s=1)
    long_ = ap.request_approval(store, host="h", checks=[], requester="a", ttl_s=10**9)
    now = datetime.now(timezone.utc)
    s = ap._parse(short["expires_at"]) - now
    lg = ap._parse(long_["expires_at"]) - now
    assert timedelta(seconds=50) < s <= timedelta(seconds=60)
    assert timedelta(hours=23, minutes=59) < lg <= timedelta(hours=24)
    assert short["state"] == "pending" and short["approved_by"] is None


def test_requester_cannot_approve_own_request(store):
    rec = ap.request_approval(store, host="h", checks=[], requester="alice")
    with pytest.raises(ap.ApprovalError, match="cannot approve it"):
        ap.approve(store, rec["id"], "alice")
    assert ap.get_approval(store, rec["id"])["state"] == "pending"


def test_second_person_approval_is_audited_and_not_repeatable(store):
    rec = _approved(store)
    assert rec["state"] == "approved" and rec["approved_by"] == "bob"
    assert "scan_approval_granted" in [e["action"] for e in store.audit_entries()]
    with pytest.raises(ap.ApprovalError, match="only 'pending'"):
        ap.approve(store, rec["id"], "carol")


def test_unknown_approval_is_not_found_everywhere(store):
    for call in (
        lambda: ap.approve(store, "nope", "bob"),
        lambda: ap.reject(store, "nope", "bob"),
        lambda: ap.consume(store, "nope", "bob", "run1"),
    ):
        with pytest.raises(ap.ApprovalError, match="not found"):
            call()
    assert ap.get_approval(store, "nope") is None


def test_reject_records_reason_and_blocks_use(store):
    rec = ap.request_approval(store, host="h", checks=[], requester="alice")
    out = ap.reject(store, rec["id"], "bob", note="out of scope")
    assert out["state"] == "rejected" and out["rejection_note"] == "out of scope"
    with pytest.raises(ap.ApprovalError, match="rejected"):
        ap.consume(store, rec["id"], "bob", "run1")
    with pytest.raises(ap.ApprovalError, match="only 'pending'"):
        ap.reject(store, rec["id"], "bob")


def test_consume_is_single_use_and_binds_actor_and_run(store):
    rec = _approved(store)
    out = ap.consume(store, rec["id"], "bob", "run-1")
    assert (out["state"], out["used_by"], out["run_id"]) == ("consumed", "bob", "run-1")
    with pytest.raises(ap.ApprovalError, match="single-use"):
        ap.consume(store, rec["id"], "bob", "run-2")
    assert ap.get_approval(store, rec["id"])["run_id"] == "run-1"


def test_stale_approval_is_persisted_as_expired_and_refused(store):
    rec = _approved(store)
    rows = store.approvals()
    rows[0]["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    store.set_approvals(rows)
    with pytest.raises(ap.ApprovalError, match="expired"):
        ap.consume(store, rec["id"], "bob", "run-1")
    assert store.approvals()[0]["state"] == "expired"  # the record now agrees with the rule


def test_pending_lists_only_live_pending_and_expires_stale_ones(store):
    live = ap.request_approval(store, host="h", checks=[], requester="a")
    stale = ap.request_approval(store, host="h2", checks=[], requester="a")
    rows = store.approvals()
    for r in rows:
        if r["id"] == stale["id"]:
            r["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    store.set_approvals(rows)
    assert [r["id"] for r in ap.pending(store)] == [live["id"]]


@pytest.mark.parametrize(
    "record,fragment",
    [
        (None, "not found"),
        ({"state": "pending"}, "still pending"),
        ({"state": "expired"}, "expired"),
        ({"state": "rejected"}, "rejected"),
        ({"state": "consumed"}, "single-use"),
        ({"state": "revoked"}, "revoked"),
        ({"state": "weird"}, "state 'weird'"),
        ({"state": "approved", "expires_at": None}, "no readable expiry"),
        ({"state": "approved", "expires_at": "garbage"}, "no readable expiry"),
        ({"state": "approved", "expires_at": "2000-01-01T00:00:00+00:00"}, "expired"),
    ],
)
def test_usability_refuses_every_non_approved_or_unreadable_state(record, fragment):
    ok, why = ap.usability(record)
    assert ok is False and fragment in why


def test_usability_accepts_a_live_approval_with_naive_timestamp_as_utc():
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).replace(tzinfo=None).isoformat()
    assert ap.usability({"state": "approved", "expires_at": future}) == (True, "")


def test_parse_handles_datetimes_and_junk():
    naive = datetime(2030, 1, 1)
    assert ap._parse(naive).tzinfo is not None
    assert ap._parse(datetime(2030, 1, 1, tzinfo=timezone(timedelta(hours=2)))).utcoffset() == timedelta(0)
    assert ap._parse("") is None and ap._parse("not a date") is None and ap._parse(object()) is None


def test_revoke_requires_actor_and_reason_and_blocks_later_use(store):
    rec = _approved(store)
    with pytest.raises(ap.ApprovalError, match="non-empty"):
        ap.revoke(store, rec["id"], " ", "why")
    with pytest.raises(ap.ApprovalError, match="non-empty"):
        ap.revoke(store, rec["id"], "bob", "")
    out = ap.revoke(store, rec["id"], "carol", "host reassigned")
    assert out["state"] == "revoked" and out["revocation_reason"] == "host reassigned"
    with pytest.raises(ap.ApprovalError, match="revoked"):
        ap.consume(store, rec["id"], "bob", "r")
    with pytest.raises(ap.ApprovalError, match="already revoked"):
        ap.revoke(store, rec["id"], "carol", "again")


def test_a_consumed_approval_cannot_be_revoked_and_missing_one_refuses(store):
    rec = _approved(store)
    ap.consume(store, rec["id"], "bob", "run-1")
    with pytest.raises(ap.ApprovalError, match="Consumed"):
        ap.revoke(store, rec["id"], "carol", "too late")
    with pytest.raises(ap.ApprovalError, match="not found"):
        ap.revoke(store, "missing", "carol", "x")
    assert store.approvals()[0]["state"] == "consumed"


# --- store -----------------------------------------------------------------


def test_state_dir_honours_override_env(tmp_path, monkeypatch):
    monkeypatch.setenv(st.ENV_STATE_DIR, str(tmp_path / "x"))
    assert st.state_dir() == (tmp_path / "x").resolve()
    monkeypatch.setenv(st.ENV_STATE_DIR, "")
    assert st.state_dir().name == "security_scan"


def test_collections_round_trip_and_non_lists_read_as_empty(store):
    store.set_targets([{"host": "a"}])
    store.set_findings([{"id": 1}])
    store.set_runs([{"id": "r"}])
    store.set_schedule({"every": "daily"})
    assert store.targets() == [{"host": "a"}] and store.findings() == [{"id": 1}]
    assert store.runs() == [{"id": "r"}] and store.schedule() == {"every": "daily"}
    (store.root / st._FILES["targets"]).write_text('{"not": "a list"}', encoding="utf-8")
    assert store.targets() == []


def test_corrupt_schedule_and_runs_refuse_instead_of_reading_empty(store):
    (store.root / st._FILES["runs"]).write_text("{broken", encoding="utf-8")
    (store.root / st._FILES["schedule"]).write_text("{broken", encoding="utf-8")
    with pytest.raises(ScanStoreCorrupt):
        store.runs()
    with pytest.raises(ScanStoreCorrupt):
        store.schedule()


def test_non_dict_schedule_reads_as_empty(store):
    (store.root / st._FILES["schedule"]).write_text("[1]", encoding="utf-8")
    assert store.schedule() == {}


def test_read_json_is_lenient_strict_is_not(tmp_path):
    p = tmp_path / "f.json"
    assert st.read_json(p, "d") == "d" and st.read_json_strict(p, "d") == "d"
    p.write_text("{x", encoding="utf-8")
    assert st.read_json(p, "d") == "d"
    with pytest.raises(ScanStoreCorrupt):
        st.read_json_strict(p, "d")


def test_atomic_write_creates_parents_and_leaves_no_temp_file(tmp_path):
    p = tmp_path / "d" / "f.json"
    st.atomic_write_json(p, {"a": 1})
    assert json.loads(p.read_text()) == {"a": 1}
    assert [f.name for f in p.parent.iterdir()] == ["f.json"]


def test_atomic_write_failure_removes_temp_and_keeps_old_content(tmp_path, monkeypatch):
    p = tmp_path / "f.json"
    st.atomic_write_json(p, {"v": 1})
    monkeypatch.setattr(st.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        st.atomic_write_json(p, {"v": 2})
    assert json.loads(p.read_text()) == {"v": 1}
    assert [f.name for f in tmp_path.iterdir()] == ["f.json"]


def test_kill_switch_defaults_off_without_a_file_and_persists_flips(store):
    assert store.kill_switch_enabled() is False
    out = store.set_kill_switch(True, "alice", "incident")
    assert out["enabled"] is True and store.kill_switch()["updated_by"] == "alice"
    assert store.kill_switch_enabled() is True
    store.set_kill_switch(False, "alice")
    assert store.kill_switch_enabled() is False


@pytest.mark.parametrize("content", ["{broken", "[]", '{"reason": "no enabled key"}'])
def test_unreadable_kill_switch_fails_closed(store, content):
    (store.root / st._FILES["kill_switch"]).write_text(content, encoding="utf-8")
    assert store.kill_switch_enabled() is True
    assert "failing closed" in store.kill_switch()["reason"]


def test_audit_chain_verifies_and_detects_edit_reorder_and_garbage(store):
    assert store.verify_audit_chain() == (True, "empty")
    store.audit("a", "one", {"k": 1})
    store.audit("b", "two")
    assert store.verify_audit_chain() == (True, "2 entries verified")
    lines = store.audit_path.read_text().splitlines()
    first = json.loads(lines[0])
    first["actor"] = "mallory"
    tampered = [json.dumps(first, sort_keys=True), lines[1]]
    store.audit_path.write_text("\n".join(tampered) + "\n")
    ok, why = store.verify_audit_chain()
    assert not ok and "digest mismatch" in why
    store.audit_path.write_text(lines[1] + "\n" + lines[0] + "\n")
    ok, why = store.verify_audit_chain()
    assert not ok and "seq" in why
    store.audit_path.write_text(lines[0] + "\n{garbage\n")
    ok, why = store.verify_audit_chain()
    assert not ok and "not valid JSON" in why


def test_audit_after_a_garbage_line_stays_chained_to_last_good_hash(store):
    e1 = store.audit("a", "one")
    with store.audit_path.open("a") as h:
        h.write("{garbage\n")
    assert store._last_audit_hash() == e1["hash"]
    assert store.audit_entries()[1] == {"corrupt": True, "raw": "{garbage"}


def test_audit_entries_chain_seq_and_prev_hash(store):
    a = store.audit("a", "one")
    b = store.audit("b", "two", {"x": 1})
    assert (a["seq"], b["seq"], b["prev_hash"]) == (1, 2, a["hash"])


def test_interprocess_lock_is_exclusive_between_threads_and_times_out(tmp_path):
    lock = tmp_path / "l.lock"
    with st.interprocess_lock(lock):
        with pytest.raises(TimeoutError):
            with st.interprocess_lock(lock, timeout_s=0.05):
                pass
    with st.interprocess_lock(lock, timeout_s=0.05):  # released afterwards
        pass


def test_revoke_with_blank_reason_is_refused_by_the_store_itself(store):
    with pytest.raises(st.ApprovalStorageRefused, match="non-empty"):
        store.revoke_approval("x", " ", "r")


def test_deadline_for_maps_severity_to_days_with_30_day_default():
    base = datetime(2030, 1, 1, tzinfo=timezone.utc)
    assert st.deadline_for("critical", now=base) == (base + timedelta(days=7)).isoformat()
    assert st.deadline_for("INFO", now=base) == (base + timedelta(days=180)).isoformat()
    assert st.deadline_for("bogus", now=base) == (base + timedelta(days=30)).isoformat()


def test_production_without_a_database_refuses_to_build_a_store(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(
        st.ApprovalDatabase, "from_canonical", classmethod(lambda cls: (_ for _ in ()).throw(RuntimeError("no db")))
    )
    with pytest.raises(RuntimeError, match="no db"):
        ScanStore(tmp_path / "p")
