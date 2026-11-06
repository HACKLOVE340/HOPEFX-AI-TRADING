# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Rotating ``DB_ENCRYPTION_KEY`` has to leave every stored secret readable.

``docs/ONBOARDING.md`` told an operator to run
``scripts/rotate_db_encryption_key.py`` — a script that did not exist — and the
obvious way to finish the rotation without it (generate a key, update the
environment, restart) makes every ``EncryptedString`` column unreadable, because
the rows were written under the old key. ``DB_ENCRYPTION_KEY`` protects the TOTP
column, so the blast radius is every enrolled user's second factor.

These tests write rows the way the pre-rotation database holds them — under the
old key, on disk — then rotate and read them back **through the real
``EncryptedString`` TypeDecorator** with the new key in the environment. That
last step is the one that matters: it is the application's own read path, not a
helper agreeing with itself.
"""

from __future__ import annotations

import base64

import pytest
import sqlalchemy as sa

pytestmark = pytest.mark.unit

OLD_KEY_BYTES = bytes(range(32))
NEW_KEY_BYTES = bytes(range(32, 64))
OTHER_KEY_BYTES = bytes(reversed(range(32)))


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode()


def _rot():
    from scripts import rotate_db_encryption_key as rot

    return rot


@pytest.fixture
def users_db(tmp_path):
    """A real `users` table in a scratch database, and a connection to it."""
    from database.user_models import User

    engine = sa.create_engine(f"sqlite:///{tmp_path / 'users.db'}")
    User.__table__.create(engine)
    yield engine
    engine.dispose()


def _value_for(column_type, row_id: str, name: str) -> object:
    """A plausible value for a NOT NULL column this test does not care about.

    Text values are made unique per row and column, because `users.username` and
    `users.email` are UNIQUE: a constant placeholder turns the second insert into
    an IntegrityError and the test then fails for a reason it is not about.
    """
    from datetime import datetime, timezone

    if isinstance(column_type, sa.Boolean):
        return False
    if isinstance(column_type, sa.DateTime):
        return datetime(2026, 1, 1, tzinfo=timezone.utc)
    if isinstance(column_type, (sa.Integer, sa.Float, sa.Numeric)):
        return 0
    return f"{row_id}_{name}"


def _insert_totp(engine, row_id: str, stored: str | None) -> None:
    """Insert one row the way the database holds it — raw, not through the TypeDecorator.

    The column list is derived from the model rather than written out, so a
    NOT NULL column added later makes this fill it with a placeholder instead of
    turning every test in this file into an IntegrityError.
    """
    from database.user_models import User

    values: dict[str, object] = {"id": row_id, "totp_secret": stored}
    for column in User.__table__.columns:
        if column.name in values or column.primary_key or column.nullable:
            continue
        values[column.name] = _value_for(column.type, row_id, column.name)
    columns = ", ".join(values)
    placeholders = ", ".join(f":{name}" for name in values)
    with engine.begin() as conn:
        conn.execute(sa.text(f"INSERT INTO users ({columns}) VALUES ({placeholders})"), values)


def _read_through_the_app(engine, row_id: str) -> str | None:
    """Read a TOTP secret the way the application does: through `EncryptedString`.

    The caller sets `DB_ENCRYPTION_KEY` first — that is the whole point of the
    test, because the TypeDecorator decrypts with whatever key is in the
    environment, exactly as a running application does.
    """
    from database.encryption import EncryptedString

    table = sa.Table(
        "users",
        sa.MetaData(),
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("totp_secret", EncryptedString(64)),
    )
    with engine.connect() as conn:
        return conn.execute(sa.select(table.c.totp_secret).where(table.c.id == row_id)).scalar()


def _raw(engine, row_id: str) -> str | None:
    with engine.connect() as conn:
        return conn.execute(sa.text("SELECT totp_secret FROM users WHERE id = :id"), {"id": row_id}).scalar()


class TestTheHeadlineGuarantee:
    def test_an_existing_totp_secret_is_readable_after_rotation(self, users_db, monkeypatch):
        """The defect this script exists for: an existing secret survives the rotation."""
        rot = _rot()
        secret = "JBSWY3DPEHPK3PXP"  # a TOTP secret in the shape the app stores  # pragma: allowlist secret
        _insert_totp(users_db, "u1", rot.encrypt_value(OLD_KEY_BYTES, secret))

        # Before: the app reads it with the old key in the environment...
        monkeypatch.setenv("DB_ENCRYPTION_KEY", _b64(OLD_KEY_BYTES))
        assert _read_through_the_app(users_db, "u1") == secret
        # ...and returns None with the new key, which is what makes an
        # unrotated key swap a silent loss of every enrolled second factor.
        monkeypatch.setenv("DB_ENCRYPTION_KEY", _b64(NEW_KEY_BYTES))
        assert _read_through_the_app(users_db, "u1") is None

        plan = rot.build_plan(users_db, OLD_KEY_BYTES, NEW_KEY_BYTES)
        assert [r.verdict for r in plan.rows] == [rot.CANDIDATE]
        assert rot.apply_plan(users_db, plan) == 1
        assert rot.verify_after(users_db, plan) == []

        # After: the same read path returns the same secret, with the new key.
        assert _read_through_the_app(users_db, "u1") == secret

    def test_the_dry_run_writes_nothing(self, users_db, monkeypatch):
        rot = _rot()
        _insert_totp(users_db, "u1", rot.encrypt_value(OLD_KEY_BYTES, "SECRET"))
        before = _raw(users_db, "u1")

        monkeypatch.setattr(rot, "_get_engine", lambda: users_db)
        code = rot.main(["--old-key", _b64(OLD_KEY_BYTES), "--new-key", _b64(NEW_KEY_BYTES)])

        assert code == 0
        assert _raw(users_db, "u1") == before, "the default run wrote to the database"

    def test_running_it_twice_is_idempotent(self, users_db, monkeypatch):
        rot = _rot()
        _insert_totp(users_db, "u1", rot.encrypt_value(OLD_KEY_BYTES, "SECRET"))
        monkeypatch.setattr(rot, "_get_engine", lambda: users_db)
        argv = ["--old-key", _b64(OLD_KEY_BYTES), "--new-key", _b64(NEW_KEY_BYTES), "--apply"]

        assert rot.main(argv) == 0
        first = _raw(users_db, "u1")
        assert rot.main(argv) == 0
        assert _raw(users_db, "u1") == first, "a second rotation rewrote an already-rotated value"

        plan = rot.build_plan(users_db, OLD_KEY_BYTES, NEW_KEY_BYTES)
        assert plan.candidates == []
        assert [r.verdict for r in plan.rows] == [rot.ALREADY_NEW]


class TestWhatItRefuses:
    def test_a_row_that_decrypts_under_neither_key_stops_the_rotation(self, users_db, monkeypatch):
        """Fail-closed: do not rotate around a value nobody can explain."""
        rot = _rot()
        _insert_totp(users_db, "good", rot.encrypt_value(OLD_KEY_BYTES, "SECRET"))
        _insert_totp(users_db, "stranger", rot.encrypt_value(OTHER_KEY_BYTES, "SECRET"))
        before = _raw(users_db, "good")

        monkeypatch.setattr(rot, "_get_engine", lambda: users_db)
        code = rot.main(["--old-key", _b64(OLD_KEY_BYTES), "--new-key", _b64(NEW_KEY_BYTES), "--apply"])

        assert code == 1
        assert _raw(users_db, "good") == before, "it rotated rows despite an unreadable one"

    def test_skip_unreadable_rotates_the_rest_and_leaves_the_rest_alone(self, users_db, monkeypatch):
        rot = _rot()
        _insert_totp(users_db, "good", rot.encrypt_value(OLD_KEY_BYTES, "SECRET"))
        _insert_totp(users_db, "stranger", rot.encrypt_value(OTHER_KEY_BYTES, "SECRET"))
        stranger_before = _raw(users_db, "stranger")

        monkeypatch.setattr(rot, "_get_engine", lambda: users_db)
        code = rot.main(
            [
                "--old-key",
                _b64(OLD_KEY_BYTES),
                "--new-key",
                _b64(NEW_KEY_BYTES),
                "--apply",
                "--skip-unreadable",
            ]
        )

        assert code == 0
        assert _rot().decrypt_value(NEW_KEY_BYTES, _raw(users_db, "good")) == "SECRET"
        assert _raw(users_db, "stranger") == stranger_before, "the unreadable row was touched"

    def test_a_row_written_in_the_clear_is_reported_not_rotated(self, users_db):
        """`EncryptedString` degrades to plaintext with no key; that is not a failure."""
        rot = _rot()
        _insert_totp(users_db, "legacy", "JBSWY3DPEHPK3PXP")

        plan = rot.build_plan(users_db, OLD_KEY_BYTES, NEW_KEY_BYTES)

        assert [r.verdict for r in plan.rows] == [rot.PLAINTEXT]
        assert plan.candidates == []

    def test_a_tampered_ciphertext_is_reported_not_silently_dropped(self, users_db):
        rot = _rot()
        good = rot.encrypt_value(OLD_KEY_BYTES, "SECRET")
        _insert_totp(users_db, "tampered", good[:-4] + "AAAA")
        _insert_totp(users_db, "empty", "")

        plan = rot.build_plan(users_db, OLD_KEY_BYTES, NEW_KEY_BYTES)

        assert rot.UNREADABLE in [r.verdict for r in plan.rows], plan.summary()
        assert "empty" not in [r.pk for r in plan.rows], "an empty column was not treated as absent"

    def test_the_same_key_is_refused(self, users_db, monkeypatch):
        rot = _rot()
        monkeypatch.setattr(rot, "_get_engine", lambda: users_db)
        key = _b64(OLD_KEY_BYTES)
        assert rot.main(["--old-key", key, "--new-key", key]) == 2

    @pytest.mark.parametrize("bad", ["", "not-base64", _b64(b"short")])
    def test_a_key_that_is_not_a_32_byte_base64_value_is_refused(self, bad):
        assert _rot().load_key(bad) is None

    def test_a_valid_key_decodes_to_32_bytes(self):
        assert _rot().load_key(_b64(OLD_KEY_BYTES)) == OLD_KEY_BYTES


class TestTheTransaction:
    def test_a_failure_partway_rolls_back_every_row(self, tmp_path, monkeypatch):
        """One transaction: either every row rotates or none does."""
        rot = _rot()
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'probe.db'}")
        with engine.begin() as conn:
            conn.execute(sa.text("CREATE TABLE probe (id TEXT PRIMARY KEY, secret TEXT UNIQUE)"))
            conn.execute(sa.text("INSERT INTO probe VALUES ('a', 'x')"))
            conn.execute(sa.text("INSERT INTO probe VALUES ('b', 'y')"))

        # Two candidates whose new values collide on the UNIQUE constraint: the
        # second UPDATE raises, and the first must not survive the rollback.
        monkeypatch.setattr(rot, "encrypted_columns", lambda: [("probe", "secret", "id")])
        plan = rot.RotationPlan(old_key=OLD_KEY_BYTES, new_key=NEW_KEY_BYTES, columns=[("probe", "secret", "id")])
        plan.rows = [
            rot.RowPlan("probe", "a", "secret", rot.CANDIDATE, "same"),
            rot.RowPlan("probe", "b", "secret", rot.CANDIDATE, "same"),
        ]

        with pytest.raises(sa.exc.IntegrityError):
            rot.apply_plan(engine, plan)

        with engine.connect() as conn:
            values = dict(conn.execute(sa.text("SELECT id, secret FROM probe")).all())
        assert values == {"a": "x", "b": "y"}, f"a partial rotation survived: {values}"


class TestTheScanItself:
    def test_the_discovery_covers_every_encrypted_column_in_the_models(self):
        """The positive control, and the reason a new column cannot be forgotten.

        The columns are derived from `Base.metadata`, so this asserts the
        derivation reaches the real model — if it returned nothing, every
        rotation would silently succeed while changing nothing.
        """
        columns = _rot().encrypted_columns()
        assert ("users", "totp_secret", "id") in columns, columns

        from database.encryption import EncryptedString
        from database.models import Base

        declared = [
            (t.name, c.name)
            for t in Base.metadata.sorted_tables
            for c in t.columns
            if isinstance(c.type, EncryptedString)
        ]
        assert set(declared) <= {(t, c) for t, c, _ in columns}

    def test_the_verifier_is_not_vacuous(self, users_db):
        """A verifier that always returns [] would make `--apply` look safe."""
        rot = _rot()
        _insert_totp(users_db, "u1", rot.encrypt_value(OLD_KEY_BYTES, "SECRET"))
        plan = rot.build_plan(users_db, OLD_KEY_BYTES, NEW_KEY_BYTES)
        rot.apply_plan(users_db, plan)
        assert rot.verify_after(users_db, plan) == []

        with users_db.begin() as conn:  # break the row the way a bad rotation would
            conn.execute(sa.text("UPDATE users SET totp_secret = :v WHERE id = 'u1'"), {"v": "not-ciphertext"})
        assert rot.verify_after(users_db, plan), "the verifier accepted a row it cannot decrypt"

    def test_it_reports_what_it_changed_rather_than_a_bare_count(self, users_db):
        rot = _rot()
        _insert_totp(users_db, "u1", rot.encrypt_value(OLD_KEY_BYTES, "SECRET"))
        plan = rot.build_plan(users_db, OLD_KEY_BYTES, NEW_KEY_BYTES)
        assert "will be re-encrypted" in plan.summary()
        assert "1 value(s)" in plan.summary()


class TestEnableOnAnExistingDeployment:
    """A deployment that has never had a key gets one with `--enable` (A21 item 3, 2026-10-22).

    Adding DB_ENCRYPTION_KEY by hand to such a deployment makes stored plaintext
    secrets unreadable: the app reads a value longer than the minimum ciphertext
    length as ciphertext, fails to decrypt it, and returns None. Short values read
    back unchanged, so the lockout depends on length. `--enable` encrypts every
    stored value under the new key first, whatever its length.
    """

    # 56 base32 characters: long enough that the app decodes it as ciphertext and loses it.
    LONG_SECRET = "JBSWY3DPEHPK3PXP" * 3 + "JBSWY3DP"  # pragma: allowlist secret
    SHORT_SECRET = "JBSWY3DPEHPK3PXP"  # pragma: allowlist secret

    def test_the_lockout_is_real_for_a_long_plaintext_secret(self, users_db, monkeypatch):
        _insert_totp(users_db, "u1", self.LONG_SECRET)
        monkeypatch.setenv("DB_ENCRYPTION_KEY", _b64(NEW_KEY_BYTES))
        assert _read_through_the_app(users_db, "u1") is None

    def test_a_short_plaintext_secret_still_reads_back_so_the_lockout_is_length_dependent(self, users_db, monkeypatch):
        _insert_totp(users_db, "u1", self.SHORT_SECRET)
        monkeypatch.setenv("DB_ENCRYPTION_KEY", _b64(NEW_KEY_BYTES))
        assert _read_through_the_app(users_db, "u1") == self.SHORT_SECRET

    @pytest.mark.parametrize("secret", ["LONG_SECRET", "SHORT_SECRET"])
    def test_enable_encrypts_each_plaintext_value_and_the_app_reads_it_back(self, users_db, monkeypatch, secret):
        rot = _rot()
        value = getattr(self, secret)
        _insert_totp(users_db, "u1", value)
        _insert_totp(users_db, "u2", None)  # NULL is not a secret and is left alone

        plan = rot.build_plan(users_db, None, NEW_KEY_BYTES, encrypt_plaintext=True)
        assert [r.verdict for r in plan.rows] == [rot.CANDIDATE]
        assert rot.apply_plan(users_db, plan) == 1
        assert rot.verify_after(users_db, plan) == []

        monkeypatch.setenv("DB_ENCRYPTION_KEY", _b64(NEW_KEY_BYTES))
        assert _read_through_the_app(users_db, "u1") == value
        assert _raw(users_db, "u1") != value

    def test_without_enable_a_short_plaintext_is_only_reported(self, users_db):
        rot = _rot()
        _insert_totp(users_db, "u1", self.SHORT_SECRET)
        plan = rot.build_plan(users_db, None, NEW_KEY_BYTES)
        assert [r.verdict for r in plan.rows] == [rot.PLAINTEXT]
        assert rot.apply_plan(users_db, plan) == 0
        assert _raw(users_db, "u1") == self.SHORT_SECRET

    def test_without_enable_a_long_plaintext_is_refused_not_guessed(self, users_db):
        """Rotation has no way to tell a long plaintext from ciphertext, so it refuses."""
        rot = _rot()
        _insert_totp(users_db, "u1", self.LONG_SECRET)
        plan = rot.build_plan(users_db, None, NEW_KEY_BYTES)
        assert [r.verdict for r in plan.rows] == [rot.UNREADABLE]
        assert rot.apply_plan(users_db, plan) == 0

    def test_a_ciphertext_shaped_value_no_key_opens_stops_the_enable(self, users_db, monkeypatch):
        rot = _rot()
        stored = rot.encrypt_value(OTHER_KEY_BYTES, "not-a-base32-value-1234567890abcdefghijklmnop")
        _insert_totp(users_db, "u1", stored)
        monkeypatch.delenv("DB_ENCRYPTION_KEY", raising=False)
        monkeypatch.setattr(rot, "_get_engine", lambda: users_db)
        assert rot.main(["--new-key", _b64(NEW_KEY_BYTES), "--enable", "--apply"]) == 1
        assert _raw(users_db, "u1") == stored

    def test_enable_applied_through_main_then_a_second_run_is_a_no_op(self, users_db, monkeypatch, capsys):
        rot = _rot()
        _insert_totp(users_db, "u1", self.LONG_SECRET)
        monkeypatch.delenv("DB_ENCRYPTION_KEY", raising=False)
        monkeypatch.setattr(rot, "_get_engine", lambda: users_db)
        assert rot.main(["--new-key", _b64(NEW_KEY_BYTES), "--enable", "--apply"]) == 0
        capsys.readouterr()
        assert rot.main(["--new-key", _b64(NEW_KEY_BYTES), "--enable"]) == 0
        assert "Dry run: 0 value(s) would be re-encrypted" in capsys.readouterr().out
        monkeypatch.setenv("DB_ENCRYPTION_KEY", _b64(NEW_KEY_BYTES))
        assert _read_through_the_app(users_db, "u1") == self.LONG_SECRET

    def test_is_base32_secret_separates_secrets_from_ciphertext(self):
        rot = _rot()
        assert rot.is_base32_secret(self.LONG_SECRET)
        assert not rot.is_base32_secret(rot.encrypt_value(OLD_KEY_BYTES, self.LONG_SECRET))

    @pytest.mark.parametrize(
        "argv",
        [
            ["--enable", "--old-key", _b64(OLD_KEY_BYTES)],
            [],  # no --enable and no old key: refused, with a pointer to --enable
        ],
        ids=["enable_with_old_key", "rotate_without_old_key"],
    )
    def test_the_two_modes_refuse_each_others_inputs(self, users_db, monkeypatch, argv):
        rot = _rot()
        monkeypatch.delenv("DB_ENCRYPTION_KEY", raising=False)
        monkeypatch.setattr(rot, "_get_engine", lambda: users_db)
        assert rot.main(["--new-key", _b64(NEW_KEY_BYTES), *argv]) == 2
