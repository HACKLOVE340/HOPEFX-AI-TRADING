# Local development — macOS and Windows

> **Authoritative** for running HOPEFX on your own machine (macOS, Windows, or a
> Linux desktop). For a server, see [`DEPLOYMENT.md`](../DEPLOYMENT.md), which
> routes every target from one table. Python **3.12** — the version the
> Dockerfile runs and the committed model artifacts are pickled on.

Local development needs no Docker and no Postgres: the app uses a SQLite file.
**Redis is required for anything that signs a user in.** One launcher per OS
does everything else, including generating `.env`.

This said "no Redis … degrades gracefully without Redis" until 2026-11-03. The
EventBus does degrade; authentication does not, and the difference is every
page in the product. `auth/service.py::_TokenBlacklist.is_revoked` refuses when
the shared store cannot answer, because a token revoked by another worker is
indistinguishable from an unreachable Redis, and `api/auth.py` turns that
refusal into `503 Authentication service temporarily unavailable` for *every*
request carrying a JWT. The policy is deliberate (`docs/ai/AI_HUB_DECISIONS.md`,
decision 3: fail closed for every role), so the development experience is to
run a Redis, not to bypass the check. Measured with Redis stopped: login
returned 200, and every authenticated call after it returned 503.

Without one, the login page accepts credentials and then the app appears
broken. Two related surfaces now agree with that: `/health/ready` refuses
traffic while Redis is unreachable (`redis_unavailable`), and
`/api/health/ready` marks the `redis` component critical in every environment
rather than only in production.

Redis runs in the devcontainer and in Gitpod
(`gitpod automations service start redis`). On a bare machine the shortest
route is `docker run -d -p 6379:6379 redis:7`, or a native install from
`redis/WINDOWS_SETUP.md` on Windows. Leave `REDIS_URL` at its generated value;
`scripts/bootstrap_dev.py` already writes one.

| OS | Launcher | What it does for you |
|---|---|---|
| macOS / Linux | `./start.sh` | generates `.env` if absent, loads it, builds the UI if stale, starts the API |
| Windows (PowerShell) | `.\start.ps1` | the above, **plus** creates `venv\` and installs requirements |
| Windows (cmd) | `start.bat` | same as `start.ps1` |

## What was verified, and how

Measured 2026-10-01. A launcher you cannot see run is a claim; this says which
is which.

| Path | Status |
|---|---|
| `scripts/bootstrap_dev.py` → `.env` + three seeded users | **Executed** (Linux), including from a path with spaces. The `.env` loads identically in python-dotenv, Docker Compose and bash. |
| `./start.sh` → API serving, `/login` returning the built UI | **Executed** (Linux, the same script macOS runs). Not run on a Mac: macOS-specific differences (BSD tools, Homebrew Python) are unverified. |
| `start.ps1`'s `.env` loader | **Executed** in PowerShell 7.4.6 on Linux. Windows PowerShell 5.1 and the rest of `start.ps1` were **not** run. |
| A `.env` written on Windows | **Simulated** with Windows text-mode newline translation; it is now LF on every OS. |
| `start.bat` | **Read only** — no `cmd.exe` was available. |

`tests/unit/test_generated_env_loads_identically_everywhere.py` holds the `.env`
rows; its PowerShell test runs wherever `pwsh` is installed (or `HOPEFX_PWSH`
names one) and says so when it skips.

## Prerequisites

- **Python 3.12** — <https://www.python.org/downloads/>. On Windows tick *Add
  python.exe to PATH*. The launchers require 3.11+, and the models under
  `ml/saved_models/` are pickled on 3.12 and load on anything else at your own risk.
- **Node.js 20+** — for the web UI. Without it the API still starts; there is
  just no UI.
- **Git**.

## macOS (and Linux desktop)

```bash
git clone https://github.com/HACKLOVE340/HOPEFX-AI-TRADING.git
cd HOPEFX-AI-TRADING
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
./start.sh                      # ./start.sh --port 8080  ·  ./start.sh --no-reload
```

`start.sh` does not create the virtualenv or install packages — the two lines
before it do. On first run it calls `scripts/bootstrap_dev.py`, which writes
`.env`, creates `hopefx.db`, seeds three accounts and installs the git hooks.

## Windows

PowerShell, from the repository folder:

```powershell
git clone https://github.com/HACKLOVE340/HOPEFX-AI-TRADING.git
cd HOPEFX-AI-TRADING
.\start.ps1                     # .\start.ps1 -Port 8080
```

If PowerShell refuses to run scripts, once:
`Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`.
From `cmd.exe` use `start.bat` instead — it does the same steps.

Windows-specific notes:

- **One virtualenv.** `start.ps1` and `start.bat` use `venv\`.
  `scripts\install.ps1` creates `.venv\` instead; using both installs everything
  twice. Pick the launcher.
- **`hdwallet` is not installed on Windows.** Its Monero dependency cannot
  compile without the Visual C++ build tools; `requirements.txt` skips it with a
  platform marker. Only crypto deposit-address generation needs it, and that
  fails loudly without it rather than inventing an address.
- **MetaTrader 5** is Windows-only; `start.ps1` installs its SDK if it can and
  carries on if it cannot.
- **Redis** is optional. To run one natively, see `redis/WINDOWS_SETUP.md`.
- **Diagnostics:** `diagnose.bat` writes a health report and changes nothing.

## The `.env` file

Generated by `scripts/bootstrap_dev.py` — the launchers call it when `.env` is
missing. It fills every secret with a fresh random value and writes the three
login passwords (`BOOTSTRAP_SUPERADMIN_PASSWORD`, `…_ADMIN_…`, `…_TRADER_…`).

**Do not create it by copying `.env.example` to `.env`.** That template ships
`APP_ENV=production` and `CHANGE_ME_*` placeholders, so startup validation
rejects it — and it still rejects it with `APP_ENV=development`, on the
placeholder JWT secret. Its `DATABASE_URL` also names the host `postgres`, which
only exists inside Docker Compose. (Twenty places in the docs said to do this
until 2026-10-01; `tests/unit/test_setup_docs_name_a_working_env_generator.py`
now fails if one comes back.)

To regenerate: delete `.env` and run `python scripts/bootstrap_dev.py`. Existing
seeded accounts are re-synced to the new passwords. Never commit `.env`.

Two defects fixed on 2026-10-01, in case an older `.env` shows them:

- **A repository path containing a space** (`C:\Users\John Smith\…`,
  `OneDrive - Company`) wrote an unquoted `DATABASE_URL`, and `./start.sh` died
  at `source .env` with `-: command not found`. Fix: delete `.env`, re-run.
- **A `.env` written on Windows** had CRLF line endings; bash then read
  `API_PORT=$'8000\r'`. Fix: same.

## Logging in

<http://localhost:8000/login> — `superadmin@hopefx.io`, `admin@hopefx.io` or
`trader@hopefx.io`, with the matching password from `.env`.

**The superadmin also needs a TOTP code.** Every Super Admin route requires a
login that proved a second factor, and no setting turns that off — the
development exception (`AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA`) was removed on
2026-11-23 by owner decision. When `python scripts/bootstrap_dev.py` runs in a
terminal (the launchers run it), it enrols TOTP for the seeded development
superadmin and prints the secret and an `otpauth://` URI **once**. Add it to an
authenticator app, then sign in with the password plus the current 6-digit
code. It does this only under `APP_ENV=development`/`dev`/`local`, never for an
account that already has TOTP, and never when `app.py` runs the bootstrap on
first start (that output is the server log). Lost the code? Delete the
development database and re-run the script. Without a code the superadmin can
still sign in and enrol by hand: `POST /api/auth/2fa/setup`, then
`POST /api/auth/2fa/confirm` with `{"code": "<6 digits>"}`, then sign in again.

## When it does not start

| Symptom | Cause |
|---|---|
| `STARTUP VALIDATION FAILED` | `.env` came from `.env.example`. Delete it and re-run the launcher. |
| `/ready` answers 503 for the first minute | Normal: components initialise in the background (about 70 s where measured). The UI serves throughout. |
| API data endpoints answer 503 indefinitely | You started `python app.py` directly. The launchers set `STARTUP_GATE=false` for development; set it yourself if you bypass them. |
| No UI, only JSON | Node.js missing, or the build failed — rerun `cd frontend && npm install && npm run build`. |

## Docker on a laptop

Not the local path. `docker-compose.yml` is the **production** stack: it runs
with `APP_ENV=production`, and the app refuses to start when `ALLOWED_ORIGINS`
is localhost-only (measured). Use it on a server, through
[`DEPLOYMENT.md`](../DEPLOYMENT.md).
