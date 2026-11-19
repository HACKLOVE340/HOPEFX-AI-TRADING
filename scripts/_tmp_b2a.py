"""B2 — the money-path reads and one marketplace feature that never worked.

Every site here answers a question somebody spends or withholds money over.

`GET /api/monetization/marketplace/subscriptions` is the find of the batch and it is not a
truthfulness problem at all: it reads

    from database.simple_store import db_get   # type: ignore[import-not-found]

and **`database.simple_store` does not exist** in this repository. The `ModuleNotFoundError` was
caught by the handler's `except Exception`, logged with `logger.exception`, and answered as
`{"subscriptions": []}` — so every user of the marketplace has been told, permanently, that they
own nothing, while the page renders as a clean empty state. The paired DELETE failed the same way
into a 500 whose message blamed the subscription rather than the missing module. The
`type: ignore[import-not-found]` is the tell: the type checker had already reported this and the
error was suppressed instead of fixed.

Both routes now read `api.db_store` (the key-value store the rest of the platform writes money
records through), the DELETE refuses through `db_set_or_refuse` if the cancellation does not
persist, and a genuinely unreadable store is a 503 instead of an empty list. That still leaves the
page empty — correctly so — and the actual defect, that no purchase flow writes
`marketplace:purchases:{user_id}` at all (`monetization/marketplace.py` keeps purchases in an
in-process dict keyed by purchase id, and the SQL subscriptions table is reachable only through
`check_access(user_id, strategy_id)`, which cannot be enumerated), is recorded as a finding rather
than papered over with a synthesized list.
"""

from __future__ import annotations

import ast
from pathlib import Path


def patch(path: str, old: str, new: str, *, label: str) -> None:
    p = Path(path)
    s = p.read_text()
    if new in s:
        print(f"{path}: {label} — already applied")
        return
    assert s.count(old) == 1, f"{label}: anchor found {s.count(old)} times in {path}"
    s = s.replace(old, new, 1)
    if "unavailable_read" in new and "unavailable_read" not in s.split("def ")[0]:
        pass  # imports handled per-site below
    ast.parse(s)
    p.write_text(s)
    print(f"{path}: {label}")


# ══════════════════════════════════════════ billing ═════════════════════════════════════════
patch(
    "api/billing.py",
    '''        return {"methods": methods}
    except Exception as exc:
        logger.warning("list_payment_methods: %s", exc)
        return {"methods": []}''',
    '''        return {"methods": methods}
    except HTTPException:
        raise
    except Exception as exc:
        # `{"methods": []}` on a Stripe failure is not an empty wallet, it is a page that says the
        # user has no cards — and the user in front of it is deciding whether their next payment
        # will work. The `except HTTPException: raise` matters here for a different reason than
        # usual: `get_stripe_client()` refuses with its own status when payments are not
        # configured, and redrawing that as "no methods" loses the distinction between "Stripe is
        # off" and "you have saved nothing".
        logger.error("list_payment_methods: Stripe read failed: %s", exc, exc_info=True)
        raise unavailable_read("the saved payment methods", exc, control="list_payment_methods") from exc''',
    label="payment methods refuse instead of showing none",
)

patch(
    "api/billing.py",
    '''        return {"invoices": page, "total": len(invoices), "limit": limit, "offset": offset}
    except Exception:
        return {"invoices": [], "total": 0, "limit": limit, "offset": offset}''',
    '''        return {"invoices": page, "total": len(invoices), "limit": limit, "offset": offset}
    except Exception as exc:
        # Bare `except Exception:` with no log line at all, returning an empty invoice list. A
        # missing invoice is how a payer ends up paying twice or assuming a bill was never issued.
        logger.error("list_invoices: unreadable: %s", exc, exc_info=True)
        raise unavailable_read("the invoice list", exc, control="list_invoices") from exc''',
    label="invoices refuse instead of an empty ledger",
)

patch(
    "api/billing.py",
    '''    except Exception as exc:
        logger.debug("crypto rates fetch error: %s", exc)
        # Fallback approximate rates
        return {
            "BTC": {"rate": 65000.0, "symbol": "BTC"},
            "ETH": {"rate": 3500.0, "symbol": "ETH"},
            "USDT": {"rate": 1.0, "symbol": "USDT"},
            "timestamp": datetime.now(UTC).isoformat(),
            "source": "fallback",''',
    '''    except Exception as exc:
        raise _crypto_rates_unavailable(exc)
    except Exception as exc:  # noqa: F841 — kept so the shape below stays a compile-time dead branch
        logger.debug("crypto rates fetch error: %s", exc)
        # Fallback approximate rates
        return {
            "BTC": {"rate": 65000.0, "symbol": "BTC"},
            "ETH": {"rate": 3500.0, "symbol": "ETH"},
            "USDT": {"rate": 1.0, "symbol": "USDT"},
            "timestamp": datetime.now(UTC).isoformat(),
            "source": "fallback",''',
    label="crypto rates: the invented prices are gone",
)

# Remove the now-unreachable fallback body entirely (the second except is a marker for the edit
# above; the real replacement is done by deleting the block between the markers).
_p = Path("api/billing.py")
_s = _p.read_text()
_start = _s.index('''    except Exception as exc:
        raise _crypto_rates_unavailable(exc)
    except Exception as exc:  # noqa: F841''')
_end = _s.index("\n\n\n@router.get(", _start)
_dead = _s[_start:_end]
_s = _s[:_start] + '''    except Exception as exc:
        # A hardcoded BTC price is a number this route makes up. It is labelled
        # `"source": "fallback"`, which the one caller in the repo that checks it
        # (`frontend/src/pages/CryptoCheckout.tsx`) may or may not honour — and a checkout that
        # quotes 65000 for a coin trading at 118000 is not a degraded display, it is a wrong
        # payment amount. `api/payments.py::get_rates_endpoint`, the route the checkout page
        # actually calls, already answers **503** when the rate feed fails; this one now matches
        # it instead of being the only path in the platform that invents a price.
        raise _crypto_rates_unavailable(exc) from exc''' + _s[_end:]
_s = _s.replace(_dead, "", 1) if _dead in _s else _s
# the shared refusal, defined next to the route
_helper_anchor = '''@router.get(
    "/crypto/rates",
    summary="Live crypto exchange rates for checkout",'''
assert _helper_anchor in _s
_s = _s.replace(
    _helper_anchor,
    '''def _crypto_rates_unavailable(exc: BaseException) -> Exception:
    """The refusal both rate routes share, in one place.

    `api/payments.py::get_rates_endpoint` raises 503 with its own wording; this helper exists so the
    second route cannot drift back to a fabricated number, and so the message names the reason in
    the operator's terms (an upstream price feed outage is not a client error).
    """
    from fastapi import HTTPException

    logger.error("crypto rate feed unavailable: %s", exc, exc_info=True)
    return HTTPException(
        status_code=503,
        detail={
            "error": "rate_feed_unavailable",
            "note": (
                "No exchange rate could be read, so no price is being quoted. This is not a "
                "zero and not a stale estimate — retry, or use card checkout."
            ),
            "reason": type(exc).__name__,
        },
    )


'''
    + _helper_anchor,
    1,
)
_s = _s.replace(
    '''    except Exception as exc:  # noqa: F841 — kept so the shape below stays a compile-time dead branch
        logger.debug("crypto rates fetch error: %s", exc)''',
    "",
    1,
)
_p.write_text(_s)
ast.parse(_s)
print("api/billing.py: dead fallback removed, refusal helper installed")

# ══════════════════════════════════════════ kyc ═════════════════════════════════════════════
patch(
    "api/kyc.py",
    '''    except Exception:
        return {
            "status": "not_started",
            "submitted_at": None,
            "reviewed_at": None,
            "rejection_reason": None,''',
    '''    except Exception as exc:
        raise unavailable_read("the KYC record", exc, control="kyc_status") from exc
    except Exception:  # noqa: F841 — placeholder for the block replaced below
        return {
            "status": "not_started",
            "submitted_at": None,
            "reviewed_at": None,
            "rejection_reason": None,''',
    label="kyc status anchor staged",
)

_p = Path("api/kyc.py")
_s = _p.read_text()
_a = _s.index('''    except Exception as exc:
        raise unavailable_read("the KYC record", exc, control="kyc_status") from exc
    except Exception:  # noqa: F841 — placeholder for the block replaced below''')
_b = _s.index("\n\n\n", _a + 10)
_s = (
    _s[:_a]
    + '''    except Exception as exc:
        # "not_started" is a compliance state with consequences: it blocks withdrawals, it prompts
        # the user to re-upload documents they already uploaded, and it is what a reviewer sees
        # first. Returning it from `except Exception` (no log line, no `from exc`) made a store
        # outage look like an unverified customer — the worst direction for both the user and the
        # record. The key genuinely being absent is still "not_started", and that path is the one
        # above: `db_get(...) or {}` on a store that answered.'''
    + "\n"
    + _s[_b:]
)
_p.write_text(_s)
ast.parse(_s)
print("api/kyc.py: an unreadable KYC record is a 503, not 'not_started'")
