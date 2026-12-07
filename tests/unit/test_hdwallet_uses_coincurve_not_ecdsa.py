"""hdwallet must keep signing secp256k1 through coincurve, not python-ecdsa.

Owner decision 2026-11-30: ecdsa 0.19.2 (GHSA-wj6h-64fc-37mp, Minerva timing on
signing and key generation, no upstream fix) is accepted because it is not on a
signing path here. That holds only while hdwallet's secp256k1 backend is
coincurve (libsecp256k1, constant-time); ecdsa supplies curve constants only.
If an hdwallet release switches the default backend, this fails loudly so the
acceptance is reviewed again. See docs/audit/evidence/dependency-triage-2026-11-30.md.
"""

from __future__ import annotations

import importlib

import pytest

hdwallet = pytest.importorskip("hdwallet")  # not installed on Windows by design


def test_secp256k1_backend_constant_is_coincurve():
    consts = importlib.import_module("hdwallet.consts")
    assert consts.SLIP10_SECP256K1_CONST.USE == "coincurve"


def test_secp256k1_keys_are_coincurve_objects():
    mod = importlib.import_module("hdwallet.eccs.slip10.secp256k1")
    names = [getattr(mod, n) for n in ("SLIP10Secp256k1PrivateKey", "SLIP10Secp256k1PublicKey", "SLIP10Secp256k1Point")]
    for cls in names:
        source_module = cls.__module__
        assert "ecdsa" not in source_module.rsplit(".", 1)[-1], source_module
        impl = importlib.import_module(source_module)
        assert hasattr(impl, "coincurve"), f"{source_module} does not use coincurve"


def test_the_product_derives_deposit_addresses_through_this_hdwallet():
    """The acceptance is about the product's own derivation, so pin that the product uses this hdwallet.

    `payments/crypto/address_generator.py` is the platform's one hdwallet consumer (BIP44/BIP84 deposit
    addresses). If it stopped importing hdwallet, or fell back to its "missing" branch, the two
    backend checks above would still pass while guarding nothing the platform runs.
    """
    import sys

    import payments.crypto.address_generator  # noqa: F401  (the package re-exports an instance under this name)

    gen = sys.modules["payments.crypto.address_generator"]
    assert gen._HDWALLET_AVAILABLE is True, "the address generator is on its hdwallet-missing branch"
    assert gen._hdwallet is hdwallet, "the address generator imported a different hdwallet module"
    derivers = (gen._BIP44HD, gen._BIP84HD, gen._HDWallet)
    assert [cls.__module__.split(".")[0] for cls in derivers] == ["hdwallet"] * 3, [c.__module__ for c in derivers]
