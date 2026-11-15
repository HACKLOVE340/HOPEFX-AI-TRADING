# 0034. Zero retention is enforced on the legs, never asserted about the vendor

- Status: accepted
- Date: 2026-11-04

## Context

BOPS row 15's reference behaviour says conversations are not retained for
training. Three different claims wear that name, and only one of them is code:

1. **what this platform stores.** `ai/gateway/audit.py` records a SHA-256 of the
   prompt and never the prompt; the response cache is the one place an answer is
   kept verbatim. Measured, already true, and a separate statement.
2. **what the vendor keeps after the call.** A contract. No Python makes a
   hosted API forget a request, and an adapter asserting it would be a control
   that cannot fail.
3. **which legs a prompt may be sent to.** Ours, and enforceable.

Before this record the platform had (1) and said nothing about (3): a deployment
could not ask for zero retention at all, and could not see the posture of the
legs it was routing to.

## Options considered

- **Declare every vendor zero-retention because their marketing says no
  training.** Costs: the platform repeats a vendor's promise as its own
  measurement, and cannot tell when the promise lapses. This is the failure
  AGENTS.md names.
- **Refuse hosted vendors entirely under the requirement.** Costs: a deployment
  with a contracted vendor (the normal enterprise case) could not use it, so the
  control would be switched off rather than configured.
- **Per-leg posture, declared by the adapter or by the deployment, enforced at
  the router.** Costs: an operator must write down which contracts they hold,
  and the record cannot verify that the declaration is true.

## Decision

`ai/gateway/retention.py` gives every leg a posture: `zero` or `standard`.
`standard` is the default and means "no claim". `zero` comes from exactly two
places — an adapter that is zero by construction (the local Ollama runtime, where
the prompt never leaves the machine) or a deployment declaration in
`AI_ZERO_RETENTION_PROVIDERS`, which is the owner writing down a contract they
hold. `AI_ZERO_RETENTION=1` turns the requirement on; a leg whose posture is not
`zero` is then skipped and named in the attempt list, and when nothing qualifies
the call is refused (`retention_not_zero`) rather than sent.

The shared response cache is bypassed in both directions under the requirement,
because a cache is the one place this platform would keep an answer verbatim.

`state()` states what is enforced ("which legs a prompt is sent to") and what is
not ("whether a permitted vendor kept its own retention term"), and the same
object is returned by `routing_status()["retention"]` and per leg, so the AI page
can show a leg that is configured but excluded.

## Consequences

Easy: a deployment can require zero retention and get a refusal instead of a
silent breach; an operator can see, per leg, what the platform believes and why.
Adding a genuinely zero-retention image or text vendor is one class attribute.

Hard: the platform still cannot observe vendor behaviour, so `zero` is only as
good as the declaration behind it. A deployment that turns the requirement on
with no declaration and no local model gets refusals — by design, and stated in
the refusal reason rather than discovered in an incident.

## Evidence

- `tests/unit/test_zero_retention_is_enforced_not_assumed.py` — 13 tests: the
  posture defaults to standard for hosted vendors, local is zero by
  construction, a declaration is believed, an unknown posture string is ignored,
  a hosted leg is skipped and named under the requirement, an undeclared-only
  deployment is refused, a declared leg is used, the streaming path applies the
  same rule, and an unreadable posture fails closed (`retention_unknown`).
- `routing_status()["chain"][role][i]` now carries `retention` and
  `retention_permitted`; exercised by the routing status tests (101 passed
  across the gateway/routing/cache files after the change).
- `scripts/gate_mutation_probe.py` name `retention_requirement_is_enforced`:
  make `_leg_permits_retention` return `True` and the cited tests go red.
