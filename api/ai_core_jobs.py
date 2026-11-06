from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from api.auth import TokenPayload, require_role

from ai.job_runner_client import RunnerClient, RunnerJobRequest

router = APIRouter(prefix="/api/ai-core/jobs", tags=["AI Core jobs"])


def _admin(user: TokenPayload = Depends(require_role("admin"))) -> TokenPayload:
    return user


@router.get("/catalog")
async def catalog(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    try:
        return await RunnerClient().catalog()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"job runner unavailable: {type(exc).__name__}"
        ) from None


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def submit(body: RunnerJobRequest, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    if body.requested_by != user.sub:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="requested_by must match the signed-in operator"
        )
    try:
        return await RunnerClient().submit(body)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"job runner submission failed: {type(exc).__name__}"
        ) from None


@router.get("/{job_id}")
async def get_job(job_id: str, _: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    try:
        return await RunnerClient().get(job_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"job runner unavailable: {type(exc).__name__}"
        ) from None


@router.post("/{job_id}/cancel")
async def cancel(job_id: str, _: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    try:
        return await RunnerClient().cancel(job_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"job runner cancellation failed: {type(exc).__name__}"
        ) from None
