"""Database failures never expose exception text through KYC logs."""

import pytest

from compliance.compliance_manager import ComplianceManager


@pytest.mark.parametrize("action", ["submit", "approve", "reject", "read"])
def test_kyc_database_error_logs_only_exception_class(action, caplog):
    def unavailable():
        raise OSError("PRIVATE_CONNECTION_VALUE")

    manager = ComplianceManager(unavailable)
    if action == "submit":
        manager.submit_kyc("operator-1", "passport")
    elif action == "approve":
        manager.approve_kyc("operator-1")
    elif action == "reject":
        manager.reject_kyc("operator-1")
    else:
        manager.get_kyc_status("operator-1")
    assert "PRIVATE_CONNECTION_VALUE" not in caplog.text
    assert "OSError" in caplog.text
