# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The dev bootstrap writes a HOPEFX_MASTER_KEY the application accepts.

Regression: the dev template used token_urlsafe(32), which is 43 characters with
no base64 padding. security/key_manager.py decodes the master key with
base64.urlsafe_b64decode, which rejects that, so a fresh clone that followed the
README could not start ("Invalid key format: Incorrect padding").
"""

import base64
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_bootstrap():
    spec = importlib.util.spec_from_file_location("bootstrap_dev", ROOT / "scripts" / "bootstrap_dev.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generated_master_key_is_32_bytes_after_decoding():
    key = _load_bootstrap()._aes256_key()
    assert len(base64.urlsafe_b64decode(key)) == 32


def test_generated_master_key_passes_the_application_check():
    from security.key_manager import KeyManager

    key = _load_bootstrap()._aes256_key()
    # Must not raise SecurityError("Invalid key format") or "must be at least 32 bytes".
    assert KeyManager._validate_key_strength(object.__new__(KeyManager), key) is None


def test_the_template_no_longer_uses_the_unpadded_generator():
    text = (ROOT / "scripts" / "bootstrap_dev.py").read_text()
    line = next(line for line in text.splitlines() if line.startswith("HOPEFX_MASTER_KEY="))
    assert "_urlsafe(" not in line
    assert "_aes256_key()" in line


def test_keys_are_fresh_each_time():
    mod = _load_bootstrap()
    assert len({mod._aes256_key() for _ in range(5)}) == 5
