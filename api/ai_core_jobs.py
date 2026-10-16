# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The AI Core job surface: what may be asked of the bounded runner, and what is refused.

Three things live here, and the split is the point:

* ``GET /kits`` — the **control-plane** catalogue. It answers with the approved
  kits, their pins, their datasets and the fields that are not yet released. It
  never contacts the runner, so it works when the runner is down, which is the
  only state this deployment has ever been in. The runner's own catalog is a
  separate call (``GET /catalog``) that returns 503 when unreachable, and the
  console shows both side by side rather than letting one imply the other.
* ``POST /verify`` — a dry run. It verifies a request exactly as ``POST ""``
  would, returns the manifest that would be pinned, and sends nothing. An
  operator can therefore see the identity tuple BEFORE committing to it.
* ``POST ""`` — verification, then dispatch. A refused request never reaches the
  runner: it returns 409 with the named reasons, because "the kit you pinned is
  not the reviewed one" is a conflict with the approved state of the world and
  not a malformed body.
* ``GET ""`` — the runner's history. The job console used to track only the ids
  submitted from the browser it was open in, and said so in its own copy, so a
  job run from another session or before a reload was invisible. The runner keeps
  one record per job on disk and is the only component that can answer "what has
  actually executed here", so the console asks it instead of the browser.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel

from ai.hub import kit_verifier
from ai.job_runner_client import (
    RunnerClient,
    RunnerJobRequest,
    RunnerRefused,
    UnverifiedJobManifest,
    runner_client,
    verify_and_pin,
)
from api.auth import TokenPayload, require_role

router = APIRouter(prefix="/api/ai-core/jobs", tags=["AI Core jobs"])


def _admin(user: TokenPayload = Depends(require_role("admin"))) -> TokenPayload:
    return user


def _runner_resolver() -> Callable[[], RunnerClient]:
    """A dependency that hands back a *resolver*, not a client.

    Three properties, and each one is a decision rather than a convenience:

    * **One place builds the client.** The four routes each called
      ``RunnerClient()`` with no arguments, so every one of them took the
      constructor's deliberate "no endpoint" default and this whole surface
      answered 503 by construction. That is G01 — the expansion plan's one
      requirement with a *confirmed blocked path* — and the reason the refusal
      never said which setting would unblock it.
    * **Lazily.** A FastAPI dependency runs before the handler body, so a
      dependency that returned a built client would construct one on every
      request — including the ones the verifier refuses before dispatch. A
      refused job must not reach the runner client in any sense, which is what
      ``test_a_submission_with_a_tampered_pin_is_refused_before_the_runner_is_called``
      asserts, so resolution happens at the call site and nowhere else.
    * **Failures are named, and named by the routes.** An unset endpoint, a
      malformed one, a URL carrying credentials and a missing secret each raise
      `RunnerNotConfigured`, whose message says which setting to fix. It is a
      `RuntimeError`, so each route's existing `except RuntimeError` maps it to
      503 ("ask again later") with the message intact — the mapping table stays
      in one place instead of gaining a second copy in a dependency.

      That last point was a defect found by the acceptance test rather than by
      review: the first version of this dependency raised `HTTPException(503)`
      itself, and the routes' own `except Exception` then caught that exception
      and rewrapped it as `"job runner unavailable: HTTPException"` — so the
      surface built specifically to tell an operator which knob to turn answered
      with the name of an exception class. Nothing raises `HTTPException` here.
    """

    return runner_client


class JobVerificationRequest(BaseModel):
    """A job request to verify without dispatching.

    It reuses `RunnerJobRequest` so the dry run and the real submission are
    checked by the same code on the same shape. `requested_by` is not required
    here: nothing is dispatched, so nothing is attributed.
    """

    request: RunnerJobRequest


def _refused(verdict: kit_verifier.KitVerdict) -> HTTPException:
    """A refusal that says which rule, and why, in the response body."""
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "message": (
                "This job was refused by the approved-kit verifier. Nothing was sent to the runner; "
                "each reason below names the rule it broke."
            ),
            "refusals": [r.as_dict() for r in verdict.refusals],
            "unverified": [u.as_dict() for u in verdict.unverified],
            "manifest": dict(verdict.manifest or {}),
            "verifier": "ai/hub/kit_verifier.py",
        },
    )


@router.get("/kits")
async def kit_catalog(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """The control-plane kit catalogue. No runner contact, so it works offline."""
    return kit_verifier.control_plane_surface()


@router.post("/verify")
async def verify_job_request(body: JobVerificationRequest, _: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Verify a request and return the manifest that would be pinned. Sends nothing."""
    verdict, _pinned = verify_and_pin(body.request)
    result = verdict.as_dict()
    result["would_dispatch"] = verdict.allowed
    result["would_run"] = verdict.runnable
    return result


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def submit(
    body: RunnerJobRequest,
    user: TokenPayload = Depends(_admin),
    resolve: Callable[[], RunnerClient] = Depends(_runner_resolver),
) -> dict[str, Any]:
    if body.requested_by != user.sub:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="requested_by must match the signed-in operator"
        )
    verdict, pinned = verify_and_pin(body)
    if not verdict.allowed:
        raise _refused(verdict)
    try:
        submitted = await resolve().submit(pinned)
    except UnverifiedJobManifest as exc:
        # Reached only if a future edit bypassed the check above. Reported as the
        # conflict it is, not as "the runner is unavailable".
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"job runner submission failed: {type(exc).__name__}"
        ) from None
    if isinstance(submitted, dict):
        # The verified identity rides back with the acceptance, so a caller can
        # record what it asked for without re-deriving it.
        submitted = {**submitted, "kit_verification": verdict.as_dict()}
    return submitted


@router.get("")
async def list_jobs(
    limit: int | None = None,
    _: TokenPayload = Depends(_admin),
    resolve: Callable[[], RunnerClient] = Depends(_runner_resolver),
) -> dict[str, Any]:
    """What the runner has actually executed, newest first.

    Declared here, above ``/{job_id}``, so the two cannot be read as the same
    route by anyone changing either: a listing answers with ``jobs`` and a record
    answers with ``job_id``, and an operator who confused the two would conclude
    that a job which ran had never existed.

    ``limit`` is forwarded, not defaulted, because the runner owns both the
    default and the ceiling. When the runner is unreachable this answers 503 with
    its own message — the console then says the history is unavailable rather than
    showing an empty list, because "nothing has ever run here" and "I cannot ask"
    are different facts and only one of them is true.

    An unauthenticated caller gets the role check's 403 before any of that.
    """

    try:
        return await resolve().list_jobs(limit=limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"job runner listing failed: {type(exc).__name__}"
        ) from None


@router.get("/catalog")
async def catalog(
    _: TokenPayload = Depends(_admin), resolve: Callable[[], RunnerClient] = Depends(_runner_resolver)
) -> dict[str, Any]:
    try:
        return await resolve().catalog()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"job runner unavailable: {type(exc).__name__}"
        ) from None


@router.get("/{job_id}")
async def get_job(
    job_id: str, _: TokenPayload = Depends(_admin), resolve: Callable[[], RunnerClient] = Depends(_runner_resolver)
) -> dict[str, Any]:
    try:
        return await resolve().get(job_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"job runner unavailable: {type(exc).__name__}"
        ) from None


@router.get("/{job_id}/artifacts/{name}")
async def artifact(
    job_id: str,
    name: str,
    _: TokenPayload = Depends(_admin),
    resolve: Callable[[], RunnerClient] = Depends(_runner_resolver),
) -> Response:
    """The bytes a job produced, so the console's verify step has something to hash.

    A digest an operator cannot re-hash is a claim. This forwards the runner's own
    ``X-Artifact-Sha256`` with the bytes, and the runner re-measures before it
    serves, so the value the console compares against is one the runner produced
    twice — once when it wrote the artifact and once when it read it back.

    A refusal keeps its name and its status. ``artifact_bytes_changed_since_
    measurement`` is a statement about evidence and must not be flattened into a
    502 that a console would render as "try again" — the one thing that must never
    happen here is a retry that turns altered evidence into a successful verify.
    """

    try:
        content, forwarded = await resolve().artifact(job_id, name)
    except RunnerRefused as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.body) from None
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"job runner artifact fetch failed: {type(exc).__name__}"
        ) from None
    return Response(
        content=content,
        media_type=forwarded.get("content-type") or "application/octet-stream",
        headers={
            key: value
            for key, value in (
                ("X-Artifact-Sha256", forwarded.get("x-artifact-sha256")),
                ("X-Artifact-Kind", forwarded.get("x-artifact-kind")),
                ("Content-Disposition", forwarded.get("content-disposition")),
            )
            if value
        },
    )


@router.post("/{job_id}/cancel")
async def cancel(
    job_id: str, _: TokenPayload = Depends(_admin), resolve: Callable[[], RunnerClient] = Depends(_runner_resolver)
) -> dict[str, Any]:
    try:
        return await resolve().cancel(job_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"job runner cancellation failed: {type(exc).__name__}"
        ) from None
