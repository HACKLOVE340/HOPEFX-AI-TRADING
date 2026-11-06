from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user
from explainability.explainer import AIExplainer
from explainability.router import create_explainability_router


def _client(explainer: AIExplainer) -> TestClient:
    app = FastAPI()
    app.include_router(create_explainability_router(explainer))
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="test-user", role="trader")
    return TestClient(app)


def test_counterfactual_route_uses_saved_prediction_and_features() -> None:
    explainer = AIExplainer()
    explanation = explainer.explain_prediction(
        model=None,
        features={"rsi": 75.0},
        prediction=0.2,
        prediction_class="SELL",
    )

    response = _client(explainer).post(
        "/api/explainability/counterfactual",
        json={"explanation_id": explanation.explanation_id, "target_prediction": "BUY"},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["current_prediction"] == "SELL"
    assert result["target_prediction"] == "BUY"
    assert result["changes_needed"][0]["feature"] == "rsi"


def test_counterfactual_route_returns_404_for_unknown_explanation() -> None:
    response = _client(AIExplainer()).post(
        "/api/explainability/counterfactual",
        json={"explanation_id": "missing", "target_prediction": "BUY"},
    )

    assert response.status_code == 404
