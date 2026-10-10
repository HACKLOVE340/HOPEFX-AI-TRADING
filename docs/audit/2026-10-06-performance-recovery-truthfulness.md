# Performance monitor recovery truthfulness — 2026-10-06

The current performance monitor incremented its rollback count before attempting promotion, re-staged the retired target before validation, and sent a successful rollback alert even if promotion raised. It never reloaded the serving predictor.

Recovery now keeps the retired target unchanged before validation, calls the same authoritative ModelRegistry.promote(previous) with every existing gate, and requires the canonical registry-bound reload_model() to return True. Only then are monitor version pointers/counts and the success alert updated. A failed gate or reload is logged and does not certify success. Automatic recovery does not use the emergency rollback exemption and no risk, OOS, P&L, artifact or trade-evidence gate was relaxed.

Three red-first regression cases failed against source blob 3f14f39d663b34ef429135214fc3d5e9ec414ab6 and passed after the repair. Expanded execution:
python -m pytest tests/unit/test_performance_recovery_contract.py tests/unit/test_performance_monitor_ext.py -q -o addopts=''
reported 42 passed in 2.09s, with the available isolated dependency paths in PYTHONPATH. Syntax compilation exited 0. Existing tests now mock the canonical reload and require no premature restaging/counting.

This repairs recovery execution and truthful reporting. It does not prove that all production trade closes feed record_trade(), distributed performance windows recover across workers, or deployment/hosted CI ran. Those remain separate production-reachability/runtime verification items. No real-money trading was enabled.
