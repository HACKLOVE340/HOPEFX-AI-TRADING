"""
Tests for the shared TOTP codec and the legacy -> vault migration.

Covers: format choice on write, dual-format reads, the migration plan
classification, refusal paths, and an ORM-level write to a SQLite
``configurations`` table.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from core import totp_secret_codec as codec
from security.key_manager import KeyManager

ROOT = Path(__file__).resolve().parents[2]


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migrate_totp_secrets_to_vault", ROOT / "scripts" / "migrate_totp_secrets_to_vault.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = mod  # dataclasses resolves string annotations via sys.modules
    spec.loader.exec_module(mod)
    return mod


mig = _load_migration()

CONFIG_KEY = "c" * 40  # CONFIG_ENCRYPTION_KEY used by the legacy format


@pytest.fixture(autouse=True)
def _isolated_codec(monkeypatch, tmp_path):
    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", CONFIG_KEY)
    monkeypatch.delenv("HOPEFX_MASTER_KEY", raising=False)
    codec.register_key_manager(None)
    yield
    codec.register_key_manager(None)


def _persistent_vault(tmp_path, monkeypatch) -> KeyManager:
    root = base64.urlsafe_b64encode(os.urandom(32)).decode()
    monkeypatch.setenv("HOPEFX_MASTER_KEY", root)
    km = KeyManager(key_store_path=str(tmp_path / "keys"))
    km.initialize(require_production_key=False)
    assert km.is_temporary_key is False
    return km


def _legacy_token(plain: str) -> str:
    fernet = codec.legacy_fernet()
    assert fernet is not None
    return fernet.encrypt(plain.encode()).decode()


# ── codec ───────────────────────────────────────────────────────────────


def test_without_vault_writes_legacy_and_round_trips():
    token = codec.encrypt_totp_secret("JBSWY3DPEHPK3PXP")
    assert not codec.is_v2(token)
    assert codec.decrypt_totp_secret(token) == "JBSWY3DPEHPK3PXP"


def test_temporary_key_still_writes_legacy(monkeypatch, tmp_path):
    km = KeyManager(key_store_path=str(tmp_path / "keys"))
    km.initialize(require_production_key=False)  # no HOPEFX_MASTER_KEY: temporary key
    assert km.is_temporary_key is True
    codec.register_key_manager(km)
    assert not codec.is_v2(codec.encrypt_totp_secret("SECRET"))


def test_persistent_vault_writes_v2_and_reads_both(monkeypatch, tmp_path):
    km = _persistent_vault(tmp_path, monkeypatch)
    codec.register_key_manager(km)
    new = codec.encrypt_totp_secret("NEWSECRET")
    assert codec.is_v2(new)
    assert codec.decrypt_totp_secret(new) == "NEWSECRET"
    legacy = _legacy_token("OLDSECRET")
    assert codec.decrypt_totp_secret(legacy) == "OLDSECRET"


def test_v2_read_without_key_manager_refuses(monkeypatch, tmp_path):
    km = _persistent_vault(tmp_path, monkeypatch)
    codec.register_key_manager(km)
    token = codec.encrypt_totp_secret("X")
    codec.register_key_manager(None)
    with pytest.raises(RuntimeError):
        codec.decrypt_totp_secret(token)


def test_missing_config_key_refuses_plaintext(monkeypatch):
    monkeypatch.delenv("CONFIG_ENCRYPTION_KEY", raising=False)
    with pytest.raises(RuntimeError):
        codec.encrypt_totp_secret("SECRET")
    with pytest.raises(RuntimeError):
        codec.decrypt_totp_secret("anything")


def test_invalid_ciphertext_raises_value_error():
    with pytest.raises(ValueError):
        codec.decrypt_totp_secret("not-a-token")


def test_both_auth_and_db_store_use_the_codec(monkeypatch):
    from api import db_store
    from auth import service

    encoded = db_store._encode_value("2fa:secret:u1", "JBSWY3DPEHPK3PXP")
    assert db_store._decode_value("2fa:secret:u1", encoded) == "JBSWY3DPEHPK3PXP"
    stored = service.encrypt_totp_secret("JBSWY3DPEHPK3PXP")
    assert service.decrypt_totp_secret(stored) == "JBSWY3DPEHPK3PXP"
    assert codec.decrypt_totp_secret(stored) == "JBSWY3DPEHPK3PXP"


# ── migration plan ──────────────────────────────────────────────────────


def test_plan_classifies_each_status(monkeypatch, tmp_path):
    km = _persistent_vault(tmp_path, monkeypatch)
    records = [
        mig.Record(mig.STORE_USERS, "1", _legacy_token("LEGACY1")),
        mig.Record(mig.STORE_USERS, "2", km.encrypt("ALREADY")),
        mig.Record(mig.STORE_USERS, "3", "garbage"),
        mig.Record(mig.STORE_USERS, "4", None),
        mig.Record(mig.STORE_CONFIG, "2fa:secret:5", mig._MALFORMED),
    ]
    plan = mig.plan_migration(records, codec.legacy_fernet(), km)
    statuses = {e.ref: e.status for e in plan.entries}
    assert statuses == {
        "1": mig.CANDIDATE,
        "2": mig.ALREADY_V2,
        "3": mig.UNREADABLE,
        "4": mig.EMPTY,
        "2fa:secret:5": mig.UNREADABLE,
    }
    cand = plan.candidates[0]
    assert codec.is_v2(cand.new)
    assert km.decrypt(cand.new) == "LEGACY1"


def test_apply_refuses_when_any_value_unreadable(monkeypatch, tmp_path):
    km = _persistent_vault(tmp_path, monkeypatch)
    plan = mig.plan_migration(
        [
            mig.Record(mig.STORE_USERS, "1", _legacy_token("OK")),
            mig.Record(mig.STORE_USERS, "2", "bad"),
        ],
        codec.legacy_fernet(),
        km,
    )
    written: dict = {}
    with pytest.raises(RuntimeError):
        mig.apply_plan(plan, {mig.STORE_USERS: lambda ref, new: written.__setitem__(ref, new)})
    assert written == {}


def test_apply_refuses_candidate_without_encrypted_payload():
    plan = mig.Plan(entries=[mig.Entry(mig.STORE_USERS, "1", mig.CANDIDATE)])
    written: list[tuple[object, str]] = []

    with pytest.raises(RuntimeError, match="candidate is missing encrypted data"):
        mig.apply_plan(plan, {mig.STORE_USERS: lambda ref, new: written.append((ref, new))})

    assert written == []


def test_apply_writes_every_candidate(monkeypatch, tmp_path):
    km = _persistent_vault(tmp_path, monkeypatch)
    plan = mig.plan_migration(
        [
            mig.Record(mig.STORE_USERS, "1", _legacy_token("A")),
            mig.Record(mig.STORE_CONFIG, "2fa:secret:9", _legacy_token("B")),
            mig.Record(mig.STORE_USERS, "3", km.encrypt("C")),
        ],
        codec.legacy_fernet(),
        km,
    )
    written: dict = {}
    sink = {
        mig.STORE_USERS: lambda r, n: written.__setitem__((mig.STORE_USERS, r), n),
        mig.STORE_CONFIG: lambda r, n: written.__setitem__((mig.STORE_CONFIG, r), n),
    }
    assert mig.apply_plan(plan, sink) == 2
    assert set(written) == {(mig.STORE_USERS, "1"), (mig.STORE_CONFIG, "2fa:secret:9")}
    assert km.decrypt(written[(mig.STORE_USERS, "1")]) == "A"


def test_summary_and_entries_never_contain_secret(monkeypatch, tmp_path):
    km = _persistent_vault(tmp_path, monkeypatch)
    plan = mig.plan_migration(
        [mig.Record(mig.STORE_USERS, "1", _legacy_token("TOPSECRETVALUE"))], codec.legacy_fernet(), km
    )
    blob = json.dumps(mig._summary(plan)) + repr(plan.entries[0].ref) + plan.entries[0].status
    assert "TOPSECRETVALUE" not in blob


# ── script entry-point refusals ─────────────────────────────────────────


def test_main_refuses_apply_without_backup(monkeypatch):
    assert mig.main(["--apply"]) == 2


def test_main_refuses_without_persistent_root_key(monkeypatch):
    monkeypatch.delenv("HOPEFX_MASTER_KEY", raising=False)
    with pytest.raises(SystemExit):
        mig._require_environment()


def test_main_refuses_without_config_key(monkeypatch):
    monkeypatch.delenv("CONFIG_ENCRYPTION_KEY", raising=False)
    with pytest.raises(SystemExit):
        mig._require_environment()


# ── ORM-level adapter against SQLite ────────────────────────────────────


def test_configuration_adapter_round_trip_on_sqlite(monkeypatch, tmp_path):
    sqlalchemy = pytest.importorskip("sqlalchemy")
    from sqlalchemy.orm import sessionmaker

    from database.models import Configuration
    from database.user_models import User

    engine = sqlalchemy.create_engine(f"sqlite:///{tmp_path / 'c.db'}")
    Configuration.__table__.create(engine)
    User.__table__.create(engine)
    Session = sessionmaker(bind=engine)
    km = _persistent_vault(tmp_path, monkeypatch)

    legacy_value = json.dumps(_legacy_token("STORED"))
    with Session() as s:
        s.add(Configuration(environment="production", config_key="2fa:secret:42", config_value=legacy_value))
        s.add(Configuration(environment="production", config_key="2fa:secret:43", config_value="{not json"))
        s.commit()

    with Session() as s:
        plan = mig.plan_migration(mig.read_records(s), codec.legacy_fernet(), km)
        statuses = {e.ref: e.status for e in plan.entries}
        assert statuses["2fa:secret:42"] == mig.CANDIDATE
        assert statuses["2fa:secret:43"] == mig.UNREADABLE

    with Session() as s:
        ok = mig.plan_migration([r for r in mig.read_records(s) if r.ref == "2fa:secret:42"], codec.legacy_fernet(), km)
        mig.apply_plan(ok, mig.make_writers(s))
        s.commit()

    with Session() as s:
        row = s.query(Configuration).filter_by(config_key="2fa:secret:42").one()
        token = json.loads(row.config_value)
        assert codec.is_v2(token)
        assert km.decrypt(token) == "STORED"
