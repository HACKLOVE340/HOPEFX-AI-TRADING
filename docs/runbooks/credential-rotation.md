# Runbook: rotate the two exposed credentials

**Closes:** `SEC-ROTATE` (`OWNER`, Security). **Owner:** the account holder — both
credentials are account artefacts and neither can be rotated from a commit.
**Decision taken 2026-11-04:** rotate both now.

## What was exposed, and what is not known

1. **A Vercel token (`vck_…`) pasted into a chat session.** It was never written to
   disk and never entered a commit — that was verified — but it left the machine,
   so it is exposed and must be rotated. This one is unambiguous: the token's
   value is known, its scope is Vercel, and a chat transcript is not a secret store.
2. **The superadmin credential named in the AI Core spec as item 6**, described
   there as "above everything in this plan". **Its location is still unconfirmed.**
   The tracked working tree reads as placeholders, so the file or commit that holds
   it has to be named before it can be rotated. Rotation is not blocked by that;
   confirming the location is how the next exposure is prevented.

## Order matters

Rotate the **superadmin credential first**, then the Vercel token. The superadmin
credential is the higher authority; rotating the lower one first leaves the higher
one valid for longer, and every minute of that window is the same exposure.

## 1. Superadmin credential

1. Find where it lives, and write the location down in the step below — a rotation
   that cannot say what it rotated is not auditable:
   - the app's secret store (`core/secrets_manager.py` reads env plus the store),
   - the deployment environment (compose file, systemd unit, CI secret),
   - or a committed file. **If it is committed, that is a second finding**: the
     value stays in the history after rotation and the history is public to anyone
     with the repository.
2. Issue a new value in whatever authority issued the old one.
3. Update the store the app reads. For a superadmin credential this is usually both
   the deployment environment and the TOTP enrolment, because the second factor is
   bound to the account.
4. Restart the process that caches it and confirm a fresh login works.
5. Confirm the old value is refused. A rotation where the old value still works has
   rotated nothing.

## 2. Vercel token

1. Vercel → Account Settings → Tokens → revoke `vck_…` by its prefix and creation
   date. Revocation is the rotation; a new token only replaces it if something uses
   it.
2. If anything in the deployment reads that token, issue a new one **after**
   revoking, then update the consuming secret and redeploy. Order matters here too:
   revoke first, so a stolen token stops working before its replacement exists.
3. Confirm the old token is refused: `curl -H "Authorization: Bearer <old>" https://api.vercel.com/v2/user`
   must return 401/403.
4. Check nothing in the repository or its history ever carried it:

   ```bash
   git log -p --all -S 'vck_' | head
   grep -rn 'vck_' . --exclude-dir=.git --exclude-dir=node_modules
   ```

   Both must be empty apart from documentation that names the prefix (this file).

## 3. Then prove the repository is still clean

```bash
detect-secrets scan --baseline .secrets.baseline
```

`detect-secrets` is in pre-commit, so a new secret would already be blocked on
commit; this run confirms the baseline does not carry an old value that is now dead
but still counted as "expected".

## 4. Close the finding

`python scripts/correction_register.py --id SEC-ROTATE` reports the finding as
`OWNER` until the repository can see that the values are gone. It cannot see a
console, so closing it requires recording the rotation in
`docs/security/CREDENTIAL_ROTATIONS.toml`, one `[[credential]]` per value, with:

- the date (`rotated_on` — a date in the future fails rather than reading as done),
- which credential (`id` and `what`),
- where it was found (`location`, from step 1),
- how the old value was refused (`refusal_evidence` — who or what confirmed it),
- and this repository's own half (`repository_check`: the scans that would have
  found the value in the tree or the history).

Rotation without that record is a memory, not a control — the next reader cannot
tell a rotated credential from one nobody checked. The file is TOML rather than
prose in `MASTER_OUTSTANDING.md` because the probe has to read it: a record only a
person can read can only ever be closed by a person asserting it. The probe checks
the tree *first* — if a `vck_`-shaped value is still anywhere in it, the finding
reports `OPEN`, not `PARTIAL`, because that is an exposure rather than a
documentation gap.

## If something goes wrong

- **The old superadmin value still authenticates.** The store was updated in one
  place and read from another. Find every reader (`grep -rn` for the variable name
  in the deployment configuration) before trying again.
- **The Vercel token was used by a build.** Revoking it breaks that build, which is
  the correct outcome and should be expected; the new token goes in the same place
  the old one was consumed.
- **The superadmin credential turns out to be committed.** Treat it as two
  problems: rotate now, and rewrite or accept the history afterwards. Rotation
  stops the exposure; the history is a separate, slower decision.
