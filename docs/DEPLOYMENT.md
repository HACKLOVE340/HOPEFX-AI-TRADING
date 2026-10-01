# Deployment Guide — moved

> **Superseded** — the canonical deployment guide is [`DEPLOYMENT.md`](../DEPLOYMENT.md).
> It lives at the repository root and routes every
> target — macOS, Windows, a Linux VPS, push-to-deploy, Kubernetes — from one
> table. Python **3.12** (the `python:3.12-slim` Docker image).

This file was a second copy of that guide. By 2026-10-01 the two had drifted
into contradiction: this one still told readers to copy `.env.example` to `.env` (a file
startup validation rejects), tailed a Compose service called `hopefx-app` that does not
exist, installed the legacy `docker-compose` package, and named a "latest
migration" that was several revisions old. Two copies is how that happens, so
there is now one.

Where each section of the old copy lives now:

| Old section | Now |
|---|---|
| Option 1 — Docker | [`DEPLOYMENT.md` → Option 1](../DEPLOYMENT.md#option-1-docker-deployment-recommended) |
| Option 2 — systemd | [`DEPLOYMENT.md` → Option 2](../DEPLOYMENT.md#option-2-systemd-service-deployment) |
| Option 3 — Kubernetes / Helm | [`DEPLOYMENT.md` → Kubernetes / Helm](../DEPLOYMENT.md#kubernetes--helm-not-verified) (marked unverified) |
| Option 4 — minimal VPS with systemd | [`DEPLOYMENT.md` → Option 2](../DEPLOYMENT.md#option-2-systemd-service-deployment) |
| Updating a running deployment | [`docs/UPDATE_RUNBOOK.md`](UPDATE_RUNBOOK.md) |
| Database migrations | [`DEPLOYMENT.md` → Database Migrations](../DEPLOYMENT.md#database-migrations) |
| Security, monitoring, backups, email, FIX, checklist | the same headings in [`DEPLOYMENT.md`](../DEPLOYMENT.md) |
| Running it on your own machine | [`docs/LOCAL_DEVELOPMENT.md`](LOCAL_DEVELOPMENT.md) |

The full previous text is in git history: `git show eb8c473d:docs/DEPLOYMENT.md`.
