"""No-code deployment must refuse activation when compilation is unavailable."""

import pytest
from fastapi import HTTPException

from api.auth import TokenPayload
from api.nocode import DeployRequest, deploy_template


@pytest.mark.asyncio
async def test_deploy_returns_unavailable_without_a_template_compiler() -> None:
    request = DeployRequest(template_id="missing-compiler")

    with pytest.raises(HTTPException) as exc:
        await deploy_template(request, TokenPayload(sub="test-user"))

    assert exc.value.status_code == 503
    assert exc.value.detail == "Strategy template compiler is unavailable; deployment is disabled."
