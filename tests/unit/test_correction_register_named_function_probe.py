"""Regression for correction probes that accidentally pass on a missing function."""

from scripts.correction_register import FIXED, _p_f273


def test_every_named_function_probe_checks_the_function_exists():
    status, evidence = _p_f273()
    assert status == FIXED, evidence
