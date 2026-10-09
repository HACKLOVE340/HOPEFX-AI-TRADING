# Admin model registry-to-serving handoff — 2026-10-06

## Findings

The rollback route selected staging/other-active versions, excluding the normally retired previous model. That contradicted the qualified emergency-restore contract and failed after the registry guard was strengthened.

Both deploy and rollback attempted `engine.reload()`, which InferenceEngine does not expose. Its actual registry-bound, integrity-checked method is `reload_model()`. The routes could therefore report successful deployment/rollback without updating the serving predictor. They also swallowed reload failures as successful actions.

## Repair

Rollback selects only a non-current, previously promoted active/retired target, ordered by promotion time; staging is excluded. Registry rollback still checks unchanged artifact identity. Both controls use the canonical `reload_model()` and require its explicit True result before reporting success. A refused reload returns HTTP 503 with a truthful partial-state message: the registry change was recorded but serving reload was not verified. Promotion and 2FA authorization remain unchanged. No real-money trading setting is enabled.

The existing HTTP test fixtures now provide a qualified retired target and mock the real reload contract instead of relying on the previously dead method.

## Executed evidence

All five new caller regressions failed on the exact current API blob `17d7dbd7bdce381ba4baa92417a90562f3a11c44` before the repair. After the repair, the caller/HTTP/authorization selection reported `15 passed in 5.31s`:

`python -m pytest tests/unit/test_superadmin_registry_serving_handoff.py tests/unit/test_superadmin.py::TestMLEndpoints::test_rollback_model_403_without_2fa tests/unit/test_superadmin.py::TestMLEndpoints::test_rollback_model_200 tests/unit/test_superadmin.py::TestMLEndpoints::test_deploy_model_403_without_2fa tests/unit/test_superadmin.py::TestMLEndpoints::test_deploy_model_200 tests/unit/test_superadmin_capabilities_are_server_enforced.py -q -o addopts=''`

The controls use temporary registries or mocked promotion/reload in these tests. This is production-caller and authorization coverage, not real broker/device/deployment activation evidence. Full CI/runtime verification remains open.
