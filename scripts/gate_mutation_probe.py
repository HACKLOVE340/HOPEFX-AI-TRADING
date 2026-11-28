"""Prove that a gate row's cited test can actually fail.

Rule 1 says a control ships with evidence it can fail. Rule 4 says evidence that
resolves is not evidence that runs: a `GATE_EVIDENCE.toml` row is checked by
`scripts/gate_evidence.py` only for whether its citation *resolves*, so a row
can cite a test that passes against the broken code. `gate_evidence.py` says so
itself, and three of the seven dead controls found in this repository had tests
that passed against the broken code.

This tool closes that gap for one row at a time, by hand. It mutates the guard,
runs the cited tests, requires them to go red, and restores the file in a
`finally` block. It is NOT part of the suite: it edits tracked source in place,
and it is slow enough that running it on every push would buy less than the full
suite already does.

    python scripts/gate_mutation_probe.py            # every mutation below
    python scripts/gate_mutation_probe.py --list     # names only

It refuses to start from a dirty tree, because an interrupted run plus a dirty
tree is a source file nobody can tell apart from an edit.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

try:
    from scripts.git_env import scrubbed_env
except ImportError:  # run as `python scripts/<name>.py`: sys.path[0] is scripts/, not the repo root
    from git_env import scrubbed_env  # type: ignore[no-redef]

# Derived from this script's own location, not hardcoded: scripts/gate_mutation_probe.py
# lives one level under the repo root, so ROOT always resolves to whichever checkout
# or worktree this script was actually invoked from -- never a different one.
ROOT = pathlib.Path(__file__).resolve().parent.parent

MUTATIONS = [
    (
        "a_candidate_is_scored_at_its_own_break_even",
        "scripts/train_multisymbol_adaptive.py",
        "    threshold = ratio / (ratio + 1.0)",
        "    threshold = np.full_like(ratio, 0.5)  # MUTATION",
        "tests/unit/test_candidate_is_scored_at_its_own_break_even.py",
    ),
    (
        "directional_costs_are_measured_and_the_threshold_follows_them",
        "ml/asymmetric_objective.py",
        "return self.false_long / (self.false_long + self.false_short)",
        "return 0.5",
        "tests/unit/test_asymmetric_objective_costs_the_right_side.py",
    ),
    (
        "price_import_provenance_is_named_in_the_evidence",
        "scripts/correction_register.py",
        'if source.startswith("/tmp/") or source.startswith("/var/tmp/"):',
        "if False:",
        "tests/unit/test_market_data_freshness_is_measured.py",
    ),
    (
        "ai_core_spec_department_table_matches_the_code",
        "docs/audit/AI_CORE_SPEC.md",
        "| `markets_execution` | Markets & Execution | watch: OANDA disconnected | **partial** | 4/6 |",
        "| `markets_execution` | Markets & Execution | watch: OANDA disconnected | **running** | 6/6 |",
        "tests/unit/test_ai_core_spec_department_table_matches_the_code.py",
    ),
    (
        "department_state_is_measured_not_typed",
        "ai/departments/__init__.py",
        "if implemented == len(self.actions):",
        "if implemented >= 0:",
        "tests/unit/test_departments_say_which_are_running.py",
    ),
    (
        "engine_pause_gate_fails_closed",
        "api/trading.py",
        'value, readable = config_store.get_with_status("engine_paused")',
        'value, readable = config_store.get("engine_paused", "0"), True',
        "tests/unit/test_pause_gate_is_fail_closed.py",
    ),
    (
        "admin_job_start_requires_an_audit_row",
        "api/admin_jobs.py",
        'return bool(_audit(user, "admin_job.start", detail))',
        "return True",
        "tests/unit/test_admin_job_audit_is_required.py",
    ),
    (
        "generated_code_compiles_only_in_the_sandbox_process",
        "strategies/dynamic_registry.py",
        'return os.path.basename(sys.argv[0] or "") == "candidate.py"',
        "return True",
        "tests/unit/test_generated_code_never_runs_in_the_trading_process.py",
    ),
    (
        "agent_never_loads_model_authored_code_in_process",
        "brain/llm_agent.py",
        "def _static_check_strategy(code: str) -> str | None:",
        "def _static_check_strategy(code: str) -> str | None:\n    return None  # MUTATION",
        "tests/unit/test_llm_agent_uses_the_shared_sandbox.py",
    ),
    (
        "calibration_history_is_durable_and_bounded",
        "ai/core/calibration.py",
        "def _prune(agent: str, *, session: Any, model: Any, keep: int | None = None) -> int:",
        "def _prune(agent: str, *, session: Any, model: Any, keep: int | None = None) -> int:\n    return 0  # MUTATION",
        "tests/unit/test_calibration_store_is_durable_and_bounded.py",
    ),
    (
        "calibration_history_is_durable_and_bounded",
        "ai/core/calibration.py",
        "                        model_version=model_version,",
        "                        model_version=None,  # MUTATION",
        "tests/unit/test_calibration_rows_name_the_model.py",
    ),
    (
        "eval_report_is_bound_to_its_candidate",
        "ai/evals/gate.py",
        "            if provenance.candidate != expected_candidate:",
        "            if False:  # MUTATION",
        "tests/unit/test_eval_report_is_bound_to_a_candidate.py",
    ),
    (
        "eval_report_is_bound_to_its_candidate",
        "api/safe_agent_platform.py",
        "            expected_candidate=expected,",
        "            expected_candidate=None,  # MUTATION",
        "tests/unit/test_eval_report_is_bound_to_a_candidate.py",
    ),
    (
        "data_plane_has_an_internal_network",
        "docker-compose.yml",
        "  data:\n    internal: true",
        "  data:\n    internal: false  # MUTATION",
        "tests/unit/test_data_plane_is_not_published.py",
    ),
    (
        "quality_gate_blocks_measured_not_unmeasured",
        "ml/model_quality_gate.py",
        "        return tuple(code for code in self.reason_codes if code not in unmeasured_codes)",
        "        return self.reason_codes  # MUTATION",
        "tests/unit/test_model_quality_distinguishes_unmeasured_from_failed.py",
    ),
    (
        "prediction_carries_a_verified_contract",
        "ml/prediction_contract.py",
        "        if contract.digest != recorded:",
        "        if False:  # MUTATION",
        "tests/unit/test_prediction_contract_is_the_provenance.py",
    ),
    (
        "balance_shown_is_the_ledger_the_withdrawal_checks",
        "api/billing.py",
        "    if ledger_mature:",
        "    if False:  # MUTATION",
        "tests/unit/test_the_balance_says_where_it_came_from.py",
    ),
    (
        "opening_balance_reconciliation_is_idempotent",
        "payments/wallet_reconciliation.py",
        "        if wallet_manager.has_ledger_history(seed.user_id):",
        "        if False:  # MUTATION",
        "tests/unit/test_wallet_reconciliation_seeds_opening_balances.py",
    ),
    (
        "numeric_spacing_reads_the_density_scale",
        "frontend/tailwind.config.ts",
        "        '4': 'var(--dsp-4)',",
        "        '4': '1rem',  // MUTATION",
        "tests/unit/test_numeric_spacing_reaches_the_density_scale.py",
    ),
    (
        "audit_sink_failure_alarms",
        "ai/gateway/audit.py",
        "        should_fire = _CONSECUTIVE_FAILURES >= _ALARM_AFTER and not _ALARMED",
        "        should_fire = False  # MUTATION",
        "tests/unit/test_audit_sink_failure_alarms.py",
    ),
    (
        "no_credential_reaches_a_model",
        "ai/gateway/client.py",
        "        assert_no_credentials(self.prompt)",
        "        pass  # MUTATION",
        "tests/unit/test_no_credential_reaches_a_model.py",
    ),
    (
        "a_tier_above_read_requires_an_approval",
        "core/ai_tool_permissions.py",
        "        return permission.requires_approval or permission.risk is not ToolRisk.READ_ONLY",
        "        return permission.requires_approval  # MUTATION",
        "tests/unit/test_ai_tool_permissions.py",
    ),
    (
        "chat_commands_require_the_owner_and_an_approval",
        "ai/chat/policy.py",
        '    if not owners:\n        raise ChatDenied("no chat owner is configured; this bot answers nobody")',
        '    if not owners:\n        return ChatIdentity(platform=platform, sender_id=sender_id, operator="")  # MUTATION',
        "tests/unit/test_chat_commands_only_the_owner_writes.py",
    ),
    (
        "agent_thread_is_scoped_to_the_operator",
        "ai/bus/agent_bus.py",
        "            rows = list(self._threads.get(operator, ()))",
        "            rows = [row for ring in self._threads.values() for row in ring]  # MUTATION",
        "tests/unit/test_agent_bus_thread.py",
    ),
    (
        "broker_figure_export_never_invents_a_figure",
        "scripts/wallet_reconciliation.py",
        '        if balance is None:\n            skipped.append({"user_id": user, "reason": "broker returned no balance"})\n            continue',
        '        if False:  # MUTATION\n            skipped.append({"user_id": user, "reason": "broker returned no balance"})\n            continue',
        "tests/unit/test_broker_figure_export_reads_only_what_it_can.py",
    ),
    (
        "type_scale_reaches_every_literal",
        "frontend/scripts/fontsize_to_tokens.cjs",
        "  if (check && (totals.converted || totals.icons || totals.unmapped.length || totals.ambiguous.length))\n    return 1;",
        "  if (check && (totals.converted || totals.icons || totals.unmapped.length || totals.ambiguous.length))\n    return 0;  // MUTATION",
        "tests/unit/test_fontsize_codemod_only_touches_styles.py",
    ),
    (
        "memory_workspace_scoping",
        "ai/memory/tiers.py",
        '    if workspace_id is not None:\n        if str(row.get("workspace_id") or row.get("operator") or "") != workspace_id:',
        '    if False:  # MUTATION\n        if str(row.get("workspace_id") or row.get("operator") or "") != workspace_id:',
        "tests/unit/test_memory_is_scoped_to_a_workspace.py",
    ),
    (
        "price_history_import_refuses_bad_bars",
        "scripts/import_price_history.py",
        "        if high < low:\n            raise Refused(",
        "        if False:  # MUTATION\n            raise Refused(",
        "tests/unit/test_price_history_import_refuses_bad_bars.py",
    ),
    (
        "venue_evidence_refuses_more_than_it_records",
        "scripts/record_venue_evidence.py",
        '    raise Refused(f"cannot normalise side {value!r}; expected buy/long or sell/short")',
        '    return "sell"  # MUTATION',
        "tests/unit/test_venue_evidence_recorder.py",
    ),
    (
        "runner_preflight_reads_its_runbook",
        "scripts/ci/runner_preflight.py",
        "MIN_RAM_GB = 8",
        "MIN_RAM_GB = 4  # MUTATION",
        "tests/unit/test_runner_preflight_matches_its_runbook.py",
    ),
    (
        "the_ledger_seeds_itself_and_the_flag_follows_the_rows",
        "payments/wallet_reconciliation.py",
        "        if wallet_manager.has_ledger_history(user_id):\n            seeds.append(",
        "        if False:  # MUTATION\n            seeds.append(",
        "tests/unit/test_balance_reconciliation_is_automatic.py",
    ),
    (
        "the_balance_probe_needs_both_halves",
        "scripts/correction_register.py",
        '    flag_follows_rows = "resolve_withdrawal_mode(" in payments_src',
        "    flag_follows_rows = True  # MUTATION",
        "tests/unit/test_correction_register_gate.py",
    ),
    (
        "sec_rotation_record_closes_the_finding",
        "scripts/correction_register.py",
        "        if hits:",
        "        if False:  # MUTATION",
        "tests/unit/test_credentials_rotated_and_recorded.py",
    ),
    (
        "market_data_freshness_is_measured",
        "scripts/correction_register.py",
        '        if age > limit:\n            return OWNER, (\n                f"the newest cached price history',
        '        if False:  # MUTATION\n            return OWNER, (\n                f"the newest cached price history',
        "tests/unit/test_market_data_freshness_is_measured.py",
    ),
    (
        "capability_caller_explanations_expire",
        "scripts/capability_callers.py",
        '        return entry.proof_text in path.read_text(encoding="utf-8", errors="replace")',
        "        return True  # MUTATION",
        "tests/unit/test_capability_caller_screen_explains_but_never_dismisses.py",
    ),
    (
        "recurring_tasks_are_visible_and_priced",
        "ai/schedules.py",
        '            return resolved(), "module"',
        '            return None, "module"  # MUTATION',
        "tests/unit/test_every_recurring_task_is_visible_and_priced.py",
    ),
    (
        "retention_requirement_is_enforced",
        "ai/gateway/client.py",
        "        return retention.permits(provider_key, provider)",
        '        return True, "not_required"  # MUTATION',
        "tests/unit/test_zero_retention_is_enforced_not_assumed.py",
    ),
]


def _tree_is_dirty() -> bool:
    proc = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=False)
    return bool(proc.stdout.strip())


def main() -> int:
    if "--list" in sys.argv:
        for gate, rel, _old, _new, test in MUTATIONS:
            print(f"{gate}\t{rel}\t{test}")
        return 0
    if _tree_is_dirty():
        print("refusing to mutate a dirty tree: commit or stash first", file=sys.stderr)
        return 2
    failures: list[str] = []
    for gate, rel, old, new, test in MUTATIONS:
        path = ROOT / rel
        original = path.read_text()
        if original.count(old) != 1:
            failures.append(f"{gate}: mutation anchor appears {original.count(old)} times in {rel}")
            continue
        mutated = original.replace(old, new)
        try:
            path.write_text(mutated)
            proc = subprocess.run(
                # sys.executable (the interpreter already running this script), not an assumed
                # ".venv/bin/python" that may not exist in this checkout.
                [sys.executable, "-m", "pytest", test, "-x", "-q", "-p", "no:cacheprovider"],
                cwd=ROOT,
                env=scrubbed_env(),
                check=False,
                capture_output=True,
                text=True,
                timeout=900,
            )
            tail = (proc.stdout or proc.stderr).strip().splitlines()[-1:] or [""]
            if proc.returncode == 0:
                failures.append(f"{gate}: {test} still PASSED against the mutation — the row is not proven")
                print(f"UNPROVEN  {gate}: {test} passed mutated ({tail[0]})")
            else:
                print(f"PROVEN    {gate}: {test} went red ({tail[0]})")
        finally:
            path.write_text(original)
    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
