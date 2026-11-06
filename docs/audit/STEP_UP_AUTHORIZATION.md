# Stepped-up authorization — operator runbook

**What it is.** For the highest-risk superadmin actions, the platform can require a *fresh proof of
the person at the keyboard*, bound to the exact operation about to be performed. Face recognition
plus the account's own second factor (TOTP) — two independent factors, re-proved at the moment of
the action, not at the moment of login.

**Why per action, when the session is already 2FA-verified.** A session is stealable and a request
is replayable. `require_superadmin_2fa` proves that *someone* completed TOTP at login; it cannot
prove that the operator is present now, nor that the action being submitted is the one that was
authorized. The step-up proof is bound to the session, the operator, the action, the parameters and
the scope, is single-use, and expires in two minutes.

**Nothing is blocked that was not blocked before.** A superadmin always has a path: either the
dual-control approval that already exists, or a bound step-up proof. What changes under
`HOPEFX_STEP_UP=enforce` is that the approval alone is refused — by name, with the reason.

## Policy switch

| `HOPEFX_STEP_UP` | Behaviour |
| --- | --- |
| `off` | Proofs are not accepted. A presented proof is refused as `step_up_disabled` rather than silently ignored. The dual-control approval authorizes. |
| `either` *(default)* | An approval **or** a bound proof authorizes. Neither blocks the other. |
| `enforce` | A bound proof is required. An approval alone is refused as `step_up_proof_required`. Use this once references are enrolled. |

Any other value is treated as `enforce` and logged at `ERROR`: a policy that cannot be read is not
one to be quietly downgraded.

`HOPEFX_STEP_UP_EMULATED=1` enables the **emulated** matcher — a review instrument, not a
production biometric deployment. Every record it produces is labelled `emulated`.

## The operator's two round trips

1. **Ask for a challenge bound to the operation**

   ```
   POST /api/superadmin/step-up/challenge
   { "action": "trading.operator_intervention.close_position", "intervention_id": "iv-9f3c..." }
   ```

   For an intervention the binding parameters are derived **from the ledger**, not from the body:
   the operator proves the operation recorded there, not a description they typed. The response
   carries `challenge_id`, a one-time `nonce`, `factors_required: ["face", "second_factor"]`,
   `liveness.min_frames: 3`, the matcher that will be asked, and the expiry.

2. **Answer it**

   ```
   POST /api/superadmin/step-up/{challenge_id}/verify
   { "nonce": "...", "frames": [[...],[...],[...]], "totp_code": "135791" }
   ```

   Returns `proof.proof_id` when **every** factor passed. On failure the response is `403` with
   `failed_checks` naming each check that failed and why — never a bare "denied".

3. **Present the proof once, on the action itself**

   ```
   POST /api/superadmin/trading/interventions/{intervention_id}/execute
   { "step_up_proof": "sf_..." }
   ```

   The response's `authorization_basis` says which mechanism authorized the execution
   (`approval` or `step_up_proof`), and the ledger's `executing` event records the same, so a
   reader never has to infer it from which reference happens to be spent.

**Before trying**, `GET /api/superadmin/step-up/status` answers, for the calling operator: the
policy in force, the matcher (name, version, `configured`/`emulated`/`unconfigured`), whether a
reference is enrolled, and `would_refuse_with` — the exact refusal they would get. A gate that only
speaks on failure wastes an operator's time.

## What refuses, and why

| Refusal | Meaning |
| --- | --- |
| `session_not_identifiable` | the token carries no `jti`, so a proof could not be bound to a session |
| `nonce_mismatch` / `challenge_not_yours` / `session_mismatch` | the answer does not belong to this challenge |
| `challenge_expired` (120 s) | the proof is about who is present *now* |
| `challenge_already_used` | the challenge was already spent — compare-and-set, so racing verifications cannot both mint |
| `liveness_not_demonstrated` | fewer than three frames: a single frame cannot show a person rather than a file |
| `frames_are_identical` | the same frame repeated, which is what a still image captured from a screen produces |
| `no_enrolled_reference` | nothing to match against; enrol first |
| `face_did_not_match` | below the matcher's threshold — the score is recorded |
| `second_factor_missing` / `second_factor_failed` / `second_factor_not_enrolled` | the account's own TOTP |
| `biometric_matcher_not_configured` | no matcher on this deployment: a named refusal, never a pass |
| `proof_not_valid` at execution | spent, expired, another session, another operator, another action, another intervention |
| `step_up_proof_required` | `enforce` and no proof presented |
| `step_up_disabled` | `off` and a proof presented |
| `attempt_not_recorded` | the attempt could not be written to the ledger, so nothing passed |
| `step_up_unreadable` | the ledger could not be read: fail closed, `503`, nothing executed |

## What this is not

* **Liveness here is structural, not adversarial.** Frame count and frame difference defeat a
  static repeat of one image. They are **not** presentation-attack detection; that belongs to a
  configured matcher, and the emulated path is not a production enablement.
* **The emulated matcher's numbers are emulated.** `GET /api/superadmin/step-up/emulation/measurement`
  reports a measured false-accept and false-reject rate over synthetic embeddings, labelled
  `evidence_kind: emulated-device` and explicitly **not** a production false-accept measurement. A
  configured matcher must publish its own.
* **A configured matcher is a seam, not a shipped product.** `core.step_up.FaceMatcher` is the
  interface: `name`, `version`, `kind`, `match(reference, probe) -> FaceMatch`. Plugging one in is a
  change at `core.step_up.configured_matcher()` and nowhere else.

## Where the records live

| Table (SQLite, WAL) | Contents |
| --- | --- |
| `step_up_challenges` | one per attempt, bound to user, session, action, `parameters_hash`, `binding_hash`, scope, nonce hash, expiry |
| `step_up_proofs` | issued only when all factors passed; `matcher`, `matcher_kind`, expiry, single-use consumption |
| `step_up_attempts` | **append-only**: one row per factor per attempt, pass or fail, with reason, score, matcher and version |
| `step_up_references` | the enrolled reference and the `kind` it was enrolled against |

`HOPEFX_STEP_UP_LEDGER` sets the path (default `data/step_up.sqlite3`). A process-local database is
refused in the constructor: durability is not a property a caller can claim by accident.

`GET /api/superadmin/step-up/attempts/{challenge_id}` returns one challenge's whole trail — the
refusal, with its reason, is the case somebody asks about afterwards.
