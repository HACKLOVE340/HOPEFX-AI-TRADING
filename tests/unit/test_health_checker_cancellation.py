import asyncio

import pytest

from infrastructure.health import HealthChecker


def test_run_all_checks_propagates_cancellation() -> None:
    async def cancelled_check():
        raise asyncio.CancelledError

    checker = HealthChecker()
    checker._checks = {"cancelled": cancelled_check}

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(checker.run_all_checks())
