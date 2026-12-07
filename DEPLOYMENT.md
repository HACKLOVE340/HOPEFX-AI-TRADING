# Deployment Guide

> **Authoritative** for every deployment target — this table routes to the one
> guide per target. Python **3.12** (matches the `python:3.12-slim` Docker image).
> API server listens on port **8000**.

## Pick your target

| Target | Guide | Entry point |
|---|---|---|
| macOS laptop | [`docs/LOCAL_DEVELOPMENT.md`](docs/LOCAL_DEVELOPMENT.md) | `./start.sh` |
| Windows PC | [`docs/LOCAL_DEVELOPMENT.md`](docs/LOCAL_DEVELOPMENT.md) | `.\start.ps1` or `start.bat` |
| Linux VPS — bare Ubuntu server, nothing installed | [Option 1A](#option-1a-bare-server-one-command) below | `deployments/vps_bootstrap.sh` |
| Linux VPS — Docker already installed | [Option 1](#option-1-docker-deployment-recommended) below | `scripts/bootstrap_env.py`, then `docker compose up -d` |
| Push-to-deploy from GitHub `main` | [`deployments/DEPLOY_VPS.md`](deployments/DEPLOY_VPS.md) | `.github/workflows/deploy.yml` → `deployments/deploy.sh` |
| Updating a running deployment | [`docs/UPDATE_RUNBOOK.md`](docs/UPDATE_RUNBOOK.md) | `git pull --ff-only` + rebuild |
| "container hopefx-ai-trading-app-1 is unhealthy" | — | `bash scripts/diagnose_deploy.sh` |
| Kubernetes | [Kubernetes / Helm](#kubernetes--helm-not-verified) below — **not verified** | `helm/hopefx/` |

`docs/DEPLOYMENT.md` was a second copy of this guide that had drifted; it is now
a pointer here. Files that look like deployment tooling but belong to no
supporting artifacts are listed under [Supporting artifacts](#supporting-artifacts-fixed-2026-10-22).

## What was verified, and how (2026-10-01)

| Step | Status |
|---|---|
| `.env` from `scripts/bootstrap_env.py` and from `deployments/gen_env.sh` | **Executed**; both pass `config/startup_validator.py` in production mode. |
| `docker-compose.yml` `postgres` + `redis` with those secrets | **Executed**; both healthy (Redis `requirepass` enforced). |
| Dockerfile stage 1 (`npm ci --legacy-peer-deps`, Vite build) | **Executed**: 738 packages, built. |
| Dockerfile stage 2 (`apt-get`, `pip install`) | **Not executed** — the sandbox's egress policy denied `deb.debian.org`. |
| The image's CMD (`scripts/preflight.sh && python app.py`) with the app service's resolved Compose environment, Python 3.12 | **Executed** on the host against those containers: preflight 9/9 (migrations on Postgres), `/health` 200, `/ready` `true` with all 11 components healthy, `/`, `/login`, `/register`, `/dashboard`, `/admin` byte-identical to the built shell, superadmin login 200. |
| `deployments/vps_bootstrap.sh`, `deployments/deploy.sh`, host Caddy/nginx, certbot | **Read only** — they need root, DNS and a real certificate. Compose behaviour they rely on was executed. |

## Prerequisites

- Linux server (Ubuntu 22.04+ recommended)
- Python 3.12 (must match the Docker image — `python:3.12-slim`)
- Redis 7+
- PostgreSQL (the bundled Compose service is pinned to 15; keep the major version
  compatible with its existing data volume and use a planned dump/restore or
  `pg_upgrade` before changing major versions; SQLite is used automatically in
  development)
- Docker + Docker Compose (recommended)
- 4+ GB RAM (8 GB recommended for ML training)
- 20+ GB disk space

## Deployment Options

### Option 1A: bare server, one command

On a freshly installed Ubuntu 22.04/24.04 VPS whose DNS `A` record already
points at it, `deployments/vps_bootstrap.sh` does everything in Option 1 plus
the firewall, a Let's Encrypt certificate through the bundled nginx, and
renewal:

```bash
curl -fsSL https://raw.githubusercontent.com/HACKLOVE340/HOPEFX-AI-TRADING/main/deployments/vps_bootstrap.sh -o vps_bootstrap.sh
bash vps_bootstrap.sh your-domain.com you@example.com
```

It is safe to re-run. Until 2026-10-01 it could not finish on a bare server:
the bundled nginx had moved behind the `standalone-proxy` Compose profile, the
script never enabled it, and certbot's HTTP-01 challenge found nothing on port
80. It now enables the profile and writes `COMPOSE_PROFILES=standalone-proxy`
into `.env`, so later deploys keep nginx. That fix is held by a test, not by a
run on a real server — see the table above.

If something else already owns ports 80/443 (Traefik, Caddy, a host nginx), use
Option 1 instead and see `deployments/DEPLOY_VPS.md` §5.

### Option 1: Docker Deployment (Recommended)

#### 1. Install Docker and Docker Compose

```bash
# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Every script here calls the Compose PLUGIN — `docker compose`, with a space.
# If this fails, install it (do not install the old standalone `docker-compose`
# package instead; nothing in this repository is tested on it):
docker compose version || sudo apt-get install -y docker-compose-plugin
```

#### 2. Clone Repository

```bash
git clone https://github.com/HACKLOVE340/HOPEFX-AI-TRADING.git
cd HOPEFX-AI-TRADING
```

#### 3. Configure Environment

```bash
python3 scripts/bootstrap_env.py --domain your-domain.com
```

This writes `.env` (mode 0600) from `.env.example` with a freshly generated value
for every secret, and prints the superadmin, admin, trader and Grafana passwords
once — **save them before you close the terminal.**

Do not copy `.env.example` by hand. It ships fourteen `CHANGE_ME_*` placeholders,
and startup validation rejects every one of them in production. A missed
placeholder does not announce itself; the deploy stops with

```
dependency failed to start: container hopefx-ai-trading-app-1 is unhealthy
```

which is `sys.exit(1)` inside startup validation, seen from outside the
container. To read the actual reason:

```bash
docker compose logs app | grep -A 20 "STARTUP VALIDATION FAILED"
```

Three of those placeholders also have to agree with each other —
`DATABASE_URL`, `POSTGRES_PASSWORD` and `DB_PASSWORD` are one credential written
three times — which is the part hand-editing tends to get wrong in a way that
only shows up as a database the app cannot log in to. The generator handles it.

### `.env` is the only file the containers read

Every service in `docker-compose.yml` declares `env_file: .env`, which always
resolves to `.env` next to the compose file. **That is not the same thing as the
`--env-file` command-line flag**, which only replaces the file used for `${VAR}`
substitution *inside* the compose file.

Conflating the two fails silently. Generate secrets to some other path, start the
stack with `--env-file` pointing at it, and every container comes up holding
whatever the old `.env` contained. Nothing reports a problem — the deploy simply
behaves as though the new values were never written, because for the containers
they were not.

So run the generator with its default output. It warns if you send it elsewhere.

Useful flags:

```bash
# regenerate over an existing .env (keeps a timestamped backup)
#
# ONLY on a deployment that has never started. --force mints a NEW
# POSTGRES_PASSWORD, and Postgres applies that variable exactly once, when it
# initialises an empty data volume. Once the volume exists it keeps the password
# it was created with, so regenerating leaves the app presenting a password the
# database has never heard of:
#
#     FATAL:  password authentication failed for user "hopefx"
#
# If the stack has already run, either recreate the volume (destroys the data)
# or keep the .env you have. Do not regenerate to "start clean" — that is what
# breaks it.
python3 scripts/bootstrap_env.py --domain your-domain.com --force

# only the ~28 variables a production deploy requires, as bare NAME=VALUE
# lines — for hosting control panels whose environment editor takes one
# Name/Value pair per row and imports comment lines as variables named '#'
python3 scripts/bootstrap_env.py --domain your-domain.com --minimal

# NAME=VALUE lines only, full variable set
python3 scripts/bootstrap_env.py --domain your-domain.com --no-comments
```

If a hosting panel manages the environment for you, paste the `--minimal` output
into it **and** make sure the panel is what writes `.env` — otherwise a stale
`.env` on disk silently wins over everything you typed into the panel.

`deployments/gen_env.sh your-domain.com` is the shell equivalent, and is what
`vps_bootstrap.sh` runs inline. It also writes `.env.paste.txt` for hosting
control panels. Either generator is fine; do not run both.

`DB_ENCRYPTION_KEY` — the column-level encryption for stored 2FA seeds — is
generated for **new** deployments. On an existing deployment that has never had
the key, do not just add it: a stored seed longer than the minimum ciphertext
length is read back as ciphertext, fails to decrypt, and reads as empty, so
those users are locked out (shorter values read back unchanged, so the loss
depends on length). Enable it with the re-encryption step instead
(A21 item 3, 2026-10-22):

```bash
python scripts/rotate_db_encryption_key.py --new-key "$NEW" --enable           # dry run
python scripts/rotate_db_encryption_key.py --new-key "$NEW" --enable --apply --backup
# then set DB_ENCRYPTION_KEY=$NEW in the secret store and restart
```

`--enable` encrypts every value stored in the clear and refuses (exit 1) if any
value is ciphertext-shaped that no key opens; resolve those rows first. Do not
pass `--old-key` with `--enable`. A deployment that already has a key rotates it
with `--old-key OLD --new-key NEW` instead.

Things the generator deliberately leaves for you, because they come from
third-party accounts you set up after the platform is running:

| Variable | Needed for |
|----------|-----------|
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Billing. Set both, then `FEATURE_BILLING_SUBSCRIPTION=true` and restart. It ships **off** — left on with no webhook secret, startup validation hard-fails and the deploy never comes up. |
| `OANDA_API_KEY`, `OANDA_ACCOUNT_ID` | Live/practice OANDA execution. Paper trading works without them. |
| `FINNHUB_API_KEY` | Live economic calendar. Falls back to a hardcoded schedule. |
| `ANTHROPIC_API_KEY` | AI chat. Stub responses without it. |

None of these block startup.

#### 4. Build and Start

```bash
# Build images
docker compose build

# Start services
docker compose up -d

# Accounts: the app seeds superadmin@, admin@ and trader@hopefx.io at startup
# from the BOOTSTRAP_* passwords in .env. This re-runs the superadmin seed
# explicitly and is safe to skip.
# The seeded superadmin has no TOTP. It can sign in, but every Super Admin
# route refuses it until it enrols (POST /api/auth/2fa/setup, then
# /api/auth/2fa/confirm with a code) and signs in again with a code. No
# setting skips this.
docker compose exec app python3 scripts/bootstrap_prod.py

# Check logs
docker compose logs -f app
```

#### 5. Verify Deployment

```bash
# Check health — /ready turns true once background start-up finishes
curl http://localhost:8000/health
curl http://localhost:8000/ready

# Check admin panel
open http://localhost:8000/admin

# Check API docs
open http://localhost:8000/docs
```

---

### Option 2: Systemd Service Deployment

#### 1. Prepare System

```bash
# Update system
sudo apt-get update && sudo apt-get upgrade -y

# Install dependencies. 3.12 is not a preference: the committed model
# artifacts under ml/saved_models/ are pickled by CI on 3.12, and a
# different interpreter here loads them at your own risk.
sudo apt-get install -y python3.12 python3.12-venv python3.12-dev python3-pip redis-server postgresql
```

#### 2. Create Application User

```bash
sudo useradd -r -m -s /bin/bash hopefx
sudo mkdir -p /opt/hopefx-ai-trading
sudo chown hopefx:hopefx /opt/hopefx-ai-trading
```

#### 3. Install Application

```bash
# Switch to hopefx user
sudo -u hopefx -i

# Clone repository
cd /opt/hopefx-ai-trading
git clone https://github.com/HACKLOVE340/HOPEFX-AI-TRADING.git .

# Create virtual environment
python3.12 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

#### 4. Configure Database

```bash
# Create PostgreSQL database
sudo -u postgres psql << EOF
CREATE DATABASE hopefx_trading;
CREATE USER hopefx_admin WITH ENCRYPTED PASSWORD 'your_secure_password';
GRANT ALL PRIVILEGES ON DATABASE hopefx_trading TO hopefx_admin;
EOF
```

#### 5. Configure Application

```bash
# Generate secrets (never copy .env.example — startup validation rejects it)
python3 scripts/bootstrap_env.py --domain your-domain.com

# The generator targets Docker Compose: point the two DSNs at this host instead
# (DATABASE_URL / REDIS_URL use the hosts `postgres` and `redis`, which only
# exist inside Compose), using the password you gave PostgreSQL above.
nano .env
```

#### 6. Install Systemd Service

```bash
# Copy service file
sudo cp hopefx-trading.service /etc/systemd/system/

# Create log directory
sudo mkdir -p /var/log/hopefx
sudo chown hopefx:hopefx /var/log/hopefx

# Enable and start service
sudo systemctl daemon-reload
sudo systemctl enable hopefx-trading
sudo systemctl start hopefx-trading

# Check status
sudo systemctl status hopefx-trading

# View logs
sudo journalctl -u hopefx-trading -f
```

---

## Security Configuration

### 1. Firewall Setup

```bash
# Enable UFW
sudo ufw enable

# Allow SSH
sudo ufw allow 22/tcp

# Allow application port (use reverse proxy in production)
sudo ufw allow 8000/tcp

# Check status
sudo ufw status
```

### 2. SSL/TLS with Nginx (Production)

```bash
# Install Nginx
sudo apt-get install nginx certbot python3-certbot-nginx

# Create Nginx configuration
sudo nano /etc/nginx/sites-available/hopefx
```

**Nginx configuration:**
```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
# Enable site
sudo ln -s /etc/nginx/sites-available/hopefx /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx

# Get SSL certificate
sudo certbot --nginx -d your-domain.com
```

### 3. Environment Security

```bash
# Restrict .env file permissions
chmod 600 .env

# Encrypt sensitive data
# (Use ansible-vault or similar for production)
```

---

## Monitoring Setup

### 1. Application Monitoring

```bash
# Check application health
curl http://localhost:8000/health

# View system metrics
curl http://localhost:8000/admin/api/system-info
```

### 2. Log Monitoring

```bash
# Application logs
tail -f logs/hopefx_ai.log

# Error logs
tail -f logs/error.log

# Systemd logs
sudo journalctl -u hopefx-trading -f
```

### 3. Resource Monitoring

```bash
# Install monitoring tools
sudo apt-get install htop iotop

# Monitor processes
htop

# Monitor disk I/O
sudo iotop
```

---

## Backup Strategy

> **A backup that has never been restored is not a backup.** The restore
> procedure, and what to do when a backup refuses to verify, is
> [`docs/runbooks/database-restore.md`](docs/runbooks/database-restore.md).
> Walk it once before you need it.

### 1. Database Backups

The application already takes verified snapshots on a schedule —
`celery_app.database_backup` runs `database/backup.py` every 24 hours and then
`database/restore.py::verify_backup` on what it wrote, reporting `unverified`
rather than `ok` when the artefact cannot be restored. **Prefer that.** The
script below exists for hosts that do not run the Celery worker.

```bash
# Create backup script
cat > /opt/hopefx-ai-trading/backup.sh << 'EOF'
#!/bin/bash
# `pipefail` is load-bearing, not style. Without it `pg_dump | gzip` reports
# GZIP's exit status, so a failed dump exits 0 and writes a ~20-byte file while
# the script prints "Backup completed". Verified by running it.
set -euo pipefail

BACKUP_DIR="/opt/hopefx-ai-trading/backups"
DATE=$(date +%Y%m%d_%H%M%S)
DUMP="$BACKUP_DIR/db_$DATE.sql.gz"

# Backup PostgreSQL
pg_dump -U hopefx_admin hopefx_trading | gzip > "$DUMP"

# Verify it is restorable BEFORE trusting it or rotating anything away.
# Exits non-zero on an empty, truncated, unrecognised or contentless dump.
cd /opt/hopefx-ai-trading
python -m database.restore --verify "$DUMP"

# Backup configuration
tar -czf "$BACKUP_DIR/config_$DATE.tar.gz" .env credentials/

# Keep only last 30 days — after verification, never before
find "$BACKUP_DIR" -name "*.gz" -mtime +30 -delete

echo "Backup verified and completed: $DATE"
EOF

chmod +x /opt/hopefx-ai-trading/backup.sh
```

**Check the cron output, not just the file listing.** A directory full of `.gz`
files is not evidence of a working backup; a non-zero exit from the verify step
is evidence of a broken one.

### 2. Automated Backups

```bash
# Add to crontab
crontab -e

# Run daily at 2 AM
0 2 * * * /opt/hopefx-ai-trading/backup.sh >> /var/log/hopefx/backup.log 2>&1
```

---

## Scaling Considerations

### Horizontal Scaling

1. **Load Balancer**: Use Nginx/HAProxy for load balancing
2. **Multiple Instances**: Run multiple app instances
3. **Shared Database**: All instances connect to same PostgreSQL
4. **Shared Redis**: All instances use same Redis cache

### Vertical Scaling

1. **Increase RAM**: Allocate more memory for ML models
2. **CPU Optimization**: Use multi-core processing
3. **SSD Storage**: Improve I/O performance

---

## Troubleshooting

### Application Won't Start

```bash
# Check logs
sudo journalctl -u hopefx-trading -n 50

# Verify dependencies
source venv/bin/activate
pip install -r requirements.txt

# Check database connection
psql -U hopefx_admin -d hopefx_trading

# Check Redis
redis-cli ping
```

### High Memory Usage

```bash
# Check process memory
ps aux | grep python

# Optimize settings in .env
# Reduce MAX_WORKERS, ASYNC_BUFFER_SIZE

# Restart application
sudo systemctl restart hopefx-trading
```

### Database Connection Issues

```bash
# Check PostgreSQL status
sudo systemctl status postgresql

# Test connection
psql -h localhost -U hopefx_admin -d hopefx_trading

# Check firewall
sudo ufw status
```

---

## Maintenance

### Regular Updates

```bash
# Backup first!
/opt/hopefx-ai-trading/backup.sh

# Pull latest code
git pull origin main

# Update dependencies
source venv/bin/activate
pip install -r requirements.txt --upgrade

# Restart service
sudo systemctl restart hopefx-trading
```

### Log Rotation

```bash
# Create logrotate configuration
sudo nano /etc/logrotate.d/hopefx
```

```
/var/log/hopefx/*.log {
    daily
    rotate 30
    compress
    delaycompress
    notifempty
    create 0644 hopefx hopefx
    sharedscripts
    postrotate
        systemctl reload hopefx-trading > /dev/null 2>&1 || true
    endscript
}
```

---

## Email Deliverability

HOPEFX sends transactional alerts via SendGrid (primary) with raw SMTP as a
fallback. Without proper DNS authentication, emails from a server IP land in
spam. Follow these steps before enabling live alerts.

### 1. SendGrid setup

1. Create a free SendGrid account at <https://sendgrid.com>.
2. Go to **Settings → Sender Authentication → Domain Authentication** and
   authenticate your sending domain (e.g. `hopefx.io`).
3. Copy the API key from **Settings → API Keys** and set it in your environment:

```env
SENDGRID_API_KEY=SG.xxxxxxxxxxxxxxxxxxxx
SMTP_FROM=alerts@mail.hopefx.io
```

4. Configure the **Event Webhook** under **Settings → Mail Settings →
   Event Webhook**:
   - URL: `https://your-domain.com/api/email/webhook`
   - Events to enable: **Bounce**, **Spam Report**, **Unsubscribe**
   - This automatically suppresses future sends to bounced/unsubscribed
     addresses via the `email_suppressions` database table.

### 2. Required DNS records

Add these records to your domain's DNS. Replace `[YOUR_DOMAIN]` with your
actual domain (e.g. `hopefx.io`).

**SPF** — authorises SendGrid to send on your behalf:

```
Type:  TXT
Name:  @  (or mail.[YOUR_DOMAIN] for subdomain sending)
Value: v=spf1 include:sendgrid.net ~all
```

**DKIM** — cryptographic signature proving the email was not tampered with:

```
# SendGrid generates the DKIM keys during Domain Authentication.
# Copy the two CNAME records from the SendGrid dashboard and add them to DNS.
# Example (values will differ for your account):
Type:  CNAME
Name:  s1._domainkey.[YOUR_DOMAIN]
Value: s1.domainkey.u12345678.wl123.sendgrid.net

Type:  CNAME
Name:  s2._domainkey.[YOUR_DOMAIN]
Value: s2.domainkey.u12345678.wl123.sendgrid.net
```

**DMARC** — policy that tells receiving servers what to do with unauthenticated
mail. Start with `p=none` (monitor only) and tighten to `p=quarantine` once
SPF and DKIM are confirmed passing:

```
Type:  TXT
Name:  _dmarc.[YOUR_DOMAIN]
Value: v=DMARC1; p=quarantine; rua=mailto:dmarc@[YOUR_DOMAIN]
```

**Sending subdomain recommendation:**

Use `mail.[YOUR_DOMAIN]` (e.g. `mail.hopefx.io`) as the sending domain rather
than the root domain. This isolates transactional email reputation from your
main domain and simplifies SPF alignment.

```env
SMTP_FROM=alerts@mail.hopefx.io
```

### 3. Verify DNS propagation

After adding records, verify with:

```bash
# SPF
dig TXT mail.hopefx.io +short

# DMARC
dig TXT _dmarc.hopefx.io +short

# DKIM (replace s1 with your selector)
dig CNAME s1._domainkey.hopefx.io +short
```

Or use <https://mxtoolbox.com/SuperTool.aspx> for a browser-based check.

### 4. Test send

```bash
# Confirm the /health endpoint reports email as healthy
curl -s https://your-domain.com/health | python3 -m json.tool | grep email
# Expected: "email": "healthy"
```

---

## FIX Onboarding

The FIX protocol adapter (`execution/fix_adapter.py`) requires real broker
credentials before it will connect in production (`APP_ENV=production`).

### Required environment variables

| Variable | Description |
|---|---|
| `FIX_SENDER_COMP_ID` | Your firm's SenderCompID assigned by the broker |
| `FIX_TARGET_COMP_ID` | Broker's TargetCompID from their FIX spec |
| `FIX_HOST` | Broker FIX gateway hostname |
| `FIX_PORT` | Broker FIX gateway port (default: 1234 for OANDA) |

### Broker-specific notes

**OANDA FIX**
- Practice: `Host=fxpractice-fix.oanda.com Port=1234`
- Live: `Host=fxtrade-fix.oanda.com Port=1234`
- SenderCompID and TargetCompID are provided in the OANDA FIX onboarding email.
- Request FIX access via your OANDA account manager.

**IBKR TWS**
- Paper: `Host=127.0.0.1 Port=7497`
- Live: `Host=127.0.0.1 Port=7496`
- SenderCompID: assigned during IBKR FIX onboarding (contact IBKR support).
- TWS must be running locally or on the same host.

### Setup steps

1. Copy the template: `cp fix.cfg fix.cfg.local`
2. Fill in all `<CHANGE_ME_*>` values in `fix.cfg.local`
3. Set `FIX_CONFIG_FILE=fix.cfg.local` in your `.env`
4. Set `FIX_SENDER_COMP_ID`, `FIX_TARGET_COMP_ID`, `FIX_HOST`, `FIX_PORT` in `.env`
5. Run the pre-flight check: `bash scripts/preflight.sh` (the container runs it on every start)
6. **Never commit `fix.cfg.local`** — it contains credentials (already in `.gitignore`)

---

## Production Checklist

- [ ] Set unique CONFIG_ENCRYPTION_KEY and CONFIG_SALT
- [ ] Configure PostgreSQL with strong password
- [ ] Set up SSL/TLS with Nginx
- [ ] Configure firewall (UFW)
- [ ] Set up automated backups
- [ ] Configure log rotation
- [ ] Enable monitoring
- [ ] Test disaster recovery
- [ ] Document custom configurations
- [ ] Set up alerting (Discord/Telegram/Email)
- [ ] Complete FIX onboarding with broker (see §FIX Onboarding above)
- [ ] Set FIX_SENDER_COMP_ID / FIX_TARGET_COMP_ID / FIX_HOST in .env
- [ ] `bash scripts/preflight.sh` passes, and `curl localhost:8000/ready` returns `{"ready":true}`

---

## Database Migrations

`scripts/preflight.sh` runs `alembic upgrade head` before every container start,
so a Compose deployment migrates itself (measured 2026-10-01: a fresh Postgres
volume migrated to head on first start). By hand:

```bash
alembic current          # current revision
alembic upgrade head     # apply pending migrations
alembic downgrade -1     # roll back one (if needed)
```

---

## Kubernetes / Helm (not verified)

Carried over from the retired `docs/DEPLOYMENT.md`; **nothing below was run in
the 2026-10-01 consolidation.** The chart is `helm/hopefx/`. Its secret must
carry every value the production generators produce — generate a `.env` with
`scripts/bootstrap_env.py` and load it, rather than listing secrets by hand:

```bash
kubectl create namespace hopefx
kubectl create secret generic hopefx-secrets --namespace hopefx --from-env-file=.env
helm upgrade --install hopefx helm/hopefx/ --namespace hopefx \
  --set image.tag=<git-sha> --set app.env=production --atomic --timeout 5m
kubectl rollout status deployment/hopefx --namespace hopefx
helm rollback hopefx --namespace hopefx      # roll back
```

---

## Supporting artifacts (fixed 2026-10-22)

These seven files used to sit outside every supported path. Each now either
delegates to the supported path or runs the files that exist. Docker is not
available in the sandbox, so the compose and Dockerfile changes are checked
statically by `tests/unit/test_deployment_alternates_fit.py` (25 tests). The
image build itself is still unexecuted.

| File | What it is now | How it was checked |
|---|---|---|
| `deploy.sh` (repository root) | Checked wrapper: `bash deploy.sh <domain> <email>` runs `deployments/vps_bootstrap.sh` on a fresh server; `bash deploy.sh --update` runs `deployments/deploy.sh`. No secret prompts. | `bash -n`; usage exit 2; delegation tests |
| `deploy.py` | Dry-run makes no network call. Development checks `localhost:8000/api/health/live`, the same path `deployments/deploy.sh` uses. Staging and production have no built-in host: set `HOPEFX_STAGING_HEALTH_URL` / `HOPEFX_PRODUCTION_HEALTH_URL`. | `deploy.py production --dry-run` exit 0; no urlopen in dry-run |
| `deployment_guide.py` | Python version read from the root `Dockerfile` (3.12) and checked against the supported 3.11–3.12 range. OANDA credentials are required only when `LIVE_TRADING_ENABLED=true` or `PAPER_TRADING=false`. | unit tests for both rules |
| `quickstart.py` | Real script again: creates `.venv`, installs `requirements.txt` into it, creates `.env` through `scripts/bootstrap_dev.py`, creates local directories, runs `tests/unit` (optional), then the 60-second XAUUSD paper demo. | `--help`; directory and idempotency checks in a scratch copy; delegation test |
| `docker/docker-compose.yml` | Build context is the repository root. Bind mounts resolve from `docker/`. Postgres and Redis publish on `127.0.0.1` only. `api` and `worker` read `../.env`. Start with `docker compose -f docker/docker-compose.yml --env-file .env up --build` from the root. | static checks: contexts, mounts, loopback ports, required secrets |
| `docker/Dockerfile` | Copies the repository (`COPY . .`) instead of the non-existent `src/`. `docker/entrypoint.sh` runs `app.py` (server) and `core/main_loop.py` (worker), not the missing `hopefx` package. | COPY sources and entrypoint targets exist |
| `deployment/docker-compose.yml` and `deployment/Dockerfile` | Python 3.12 (models are pickled on 3.12), Postgres 16, Redis requires a password, Postgres/Redis/Grafana/Prometheus on loopback, missing `init.sql` mount removed (the schema is created by Alembic), monitoring mounts point at files that exist. | static checks; secrets required with `:?` |
| `scripts/start_dev.bat` | Delegates to `start.bat`. It no longer installs a hand-picked subset into the system Python. | text check (not run; Windows) |

**Not executed:** the image builds, `docker compose config`, and `start.bat` on
Windows. These need a Docker host and a Windows machine.

## Support

For deployment issues:
- GitHub Issues: https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues
- Documentation: See docs/LOCAL_DEVELOPMENT.md, docs/UPDATE_RUNBOOK.md, SECURITY.md

---

**Status:** Production deployment guide complete.
