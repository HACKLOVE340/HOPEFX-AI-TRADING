"""An app lifespan that closed the AI gateway's HTTP pool must not break the next test.

``app.py``'s shutdown calls ``ai.gateway.adapters.close_http_clients()``. Any
test that runs the lifespan (``with TestClient(app)``, for example
tests/integration/test_crypto_order_cancel.py) leaves the process-wide pool
closed. A later test that reaches a provider without running a lifespan of its
own then fails every leg with ``adapter_error``. Measured: three integration
files made
``test_every_ai_surface_routes_through_the_chain.py::test_end_to_end_over_http_to_a_local_model``
fail whenever they ran before it. ``tests/conftest.py`` now reopens the pool
before each test.

The two tests below run in file order. The first closes the pool, as shutdown
does. The second needs a usable pool, and without the conftest reset it fails.
"""

from __future__ import annotations


def test_1_a_lifespan_shutdown_closes_the_pool():
    import pytest

    from ai.gateway import adapters

    adapters.close_http_clients()
    # closed as shutdown leaves it: a borrow now is refused, which is the state test_2 inherits
    with pytest.raises(RuntimeError, match="shutting down"):
        with adapters._borrow_http_client(trust_environment=False):
            pass


def test_2_the_next_test_can_still_borrow_a_transport():
    from ai.gateway import adapters

    with adapters._borrow_http_client(trust_environment=False) as client:
        assert not client.is_closed
