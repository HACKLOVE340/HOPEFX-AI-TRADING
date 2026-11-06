"""The email generators must write the names the email service reads.

bootstrap_dev.py and setup_production.py wrote EMAIL_FROM and SMTP_TLS. Nothing
read them, so a generated .env silently fell back to the default sender and
TLS setting. core/email_service.py reads FROM_EMAIL and SMTP_USE_TLS.
"""

from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
GENERATORS = ["scripts/bootstrap_dev.py", "scripts/setup_production.py"]
READER = ROOT / "core" / "email_service.py"


def _env_names_written(path: pathlib.Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    return set(re.findall(r"(?:^|\n|\")\s*([A-Z][A-Z0-9_]+)=", text))


def _names_read(path: pathlib.Path) -> set[str]:
    return set(re.findall(r"getenv\(\s*\"([A-Z][A-Z0-9_]+)\"", path.read_text(encoding="utf-8")))


def test_the_email_reader_uses_the_names_we_expect():
    read = _names_read(READER)
    assert {"FROM_EMAIL", "SMTP_USE_TLS"} <= read


def test_generators_do_not_write_the_inert_names():
    for rel in GENERATORS:
        written = _env_names_written(ROOT / rel)
        assert "EMAIL_FROM" not in written, rel
        assert "SMTP_TLS" not in written, rel


def test_generators_write_the_names_the_reader_reads():
    read = _names_read(READER)
    for rel in GENERATORS:
        written = _env_names_written(ROOT / rel)
        for name in ("FROM_EMAIL", "SMTP_USE_TLS"):
            if name in written:
                assert name in read, (rel, name)
    assert "FROM_EMAIL" in _env_names_written(ROOT / "scripts/setup_production.py")
    assert "FROM_EMAIL" in _env_names_written(ROOT / "scripts/bootstrap_dev.py")
    assert "SMTP_USE_TLS" in _env_names_written(ROOT / "scripts/bootstrap_dev.py")
