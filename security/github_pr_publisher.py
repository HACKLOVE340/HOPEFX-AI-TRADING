# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
security/github_pr_publisher.py
================================
LLM auto-heal → GitHub Pull Request pipeline.

When an operator approves an LLM-generated fix in the dashboard, this
module:

  1. Resolves the target file path from the endpoint name.
  2. Fetches the current file content from GitHub via the REST API.
  3. Applies the LLM patch (replaces the vulnerable code block).
  4. Creates a new branch: auto-heal/{timestamp}-{slug}.
  5. Commits the patched file to that branch.
  6. Opens a GitHub Pull Request with a structured description.
  7. Returns the PR URL for display in the dashboard.

Configuration (env vars)
------------------------
GITHUB_TOKEN          — Personal access token or GitHub App token with
                        repo + pull_request write scopes. Required.
GITHUB_REPO           — Owner/repo slug, e.g. "HACKLOVE340/HOPEFX-AI-TRADING".
                        Defaults to the current repo detected from git remote.
GITHUB_BASE_BRANCH    — Target branch for PRs (default: "main").
GITHUB_PR_LABEL       — Label applied to auto-heal PRs (default: "auto-heal").
GITHUB_PR_DRAFT       — Ignored since ADR 0062: AI-authored PRs are always drafts.
AI_PR_MAX_OPEN        — Most open AI-authored (``auto-heal/``) PRs at once
                        (default 3). Unparseable or negative refuses.
AI_PR_MAX_PER_DAY     — Most AI-authored PRs opened per UTC day, open or
                        closed (default 3). Unparseable or negative refuses.

ADR 0062 bounds (accepted 2026-11-25, item 4, conditions 1, 4 and 5)
--------------------------------------------------------------------
- A target path in ``ai/vault/protected.py``'s floor is refused before any
  branch is created, with the reason returned (``status == "refused"``) so the
  caller records it on the pending fix.
- Workflow, hook and settings files are refused whatever the floor lists.
- Open PRs and PRs per day are capped; if the cap cannot be checked, the
  publish is refused rather than attempted.
- The PR is always a draft, carries the ``ai-authored`` label, the ``run_id``
  (or "not recorded"), the sha256 of the proposed content and "NOT REVIEWED".

Security
--------
- The LLM fix is NEVER applied directly to the working tree or committed
  without an explicit operator approval action.
- The PR is opened against the configured base branch; it requires a
  human code review before merge.
- The GitHub token is read from the environment only — never logged.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import re
import textwrap
from pathlib import PurePosixPath
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# ── Configuration ─────────────────────────────────────────────────────────────
GITHUB_TOKEN: str = os.getenv("GITHUB_TOKEN", "")
GITHUB_REPO: str = os.getenv("GITHUB_REPO", "")
GITHUB_BASE_BRANCH: str = os.getenv("GITHUB_BASE_BRANCH", "main")
GITHUB_PR_LABEL: str = os.getenv("GITHUB_PR_LABEL", "auto-heal")
GITHUB_PR_DRAFT: bool = os.getenv("GITHUB_PR_DRAFT", "false").lower() == "true"  # kept for compatibility; unused

#: Fixed branch prefix for AI-authored PRs (ADR 0062 item 4, condition 4).
AI_BRANCH_PREFIX = "auto-heal/"
#: Label every AI-authored PR carries, whatever GITHUB_PR_LABEL says.
AI_AUTHORED_LABEL = "ai-authored"
_DEFAULT_MAX_OPEN = 3
_DEFAULT_MAX_PER_DAY = 3

#: Condition 5: refused whatever ``ai/vault/protected.py`` lists today.
_WORKFLOW_PREFIXES: tuple[str, ...] = (".github/", ".git/", ".husky/", ".claude/", ".githooks/", "hooks/")
_WORKFLOW_FILES: tuple[str, ...] = (".pre-commit-config.yaml", ".pre-commit-hooks.yaml")
_SETTINGS_NAME = re.compile(r"(^|/)(settings|permissions)(\.[a-z0-9_-]+)*\.(json|ya?ml|toml)$", re.IGNORECASE)

_GITHUB_API = "https://api.github.com"
_TIMEOUT = 30.0


# ── Endpoint → file path resolver ─────────────────────────────────────────────

# Maps known API endpoint prefixes to source file paths.
# Extend this dict as new modules are added.
_ENDPOINT_FILE_MAP: dict[str, str] = {
    "/api/auth/login": "api/auth.py",
    "/api/auth/register": "api/auth.py",
    "/api/auth/refresh": "api/auth.py",
    "/api/trading/order": "api/trading.py",
    "/api/trading/positions": "api/trading.py",
    "/api/trading/signals": "api/signals.py",
    "/api/risk/": "api/risk.py",
    "/api/tca/": "api/tca.py",
    "/api/security/": "security/global_fortress.py",
    "/api/broker/": "api/broker.py",
    "/api/user/": "api/users.py",
    "/api/admin/": "api/admin.py",
    "/api/payments/": "api/payments.py",
    "/api/compliance/": "api/compliance.py",
}


def _safe_target_file(path: str) -> str:
    """Validate an explicit repository-relative target path."""
    raw = str(path or "").strip().replace("\\", "/")
    pure = PurePosixPath(raw)
    if not raw or pure.is_absolute() or ".." in pure.parts or raw.startswith(".git/"):
        raise ValueError("target_file must be a safe repository-relative path")
    return str(pure)


def _path_refusal(path: str | None) -> str | None:
    """Why *path* may not be changed by an AI-authored PR, or None if it may.

    Fail closed: anything that is not a clean repository-relative path, or
    that the vault cannot classify, is refused.
    """
    try:
        rel = _safe_target_file(path or "")
    except ValueError:
        return "target path is not a safe repository-relative path"
    lowered = rel.lower()
    if lowered.startswith(_WORKFLOW_PREFIXES) or lowered in _WORKFLOW_FILES or _SETTINGS_NAME.search(lowered):
        return f"{rel} is a workflow, hook or settings file; AI-authored PRs may not change it (ADR 0062 condition 5)"
    try:
        from ai.vault.protected import is_protected
    except Exception:  # pragma: no cover - the vault must import; refuse if it does not
        return "protected-path floor could not be loaded; refusing (ADR 0062 condition 1)"
    if is_protected(rel):
        return f"{rel} is in the protected-path floor (ai/vault/protected.py); refused before any push (ADR 0062 condition 1)"
    return None


def _cap_from_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = int(raw.strip())  # ValueError is handled by the caller as a refusal
    if value < 0:
        raise ValueError(f"{name} must not be negative")
    return value


def _cap_refusal(prs: list[dict[str, Any]], *, max_open: int, max_per_day: int, today: str) -> str | None:
    """Why the caps forbid one more AI-authored PR, or None."""
    ai_prs = [p for p in prs if str((p.get("head") or {}).get("ref", "")).startswith(AI_BRANCH_PREFIX)]
    open_count = sum(1 for p in ai_prs if p.get("state") == "open")
    today_count = sum(1 for p in ai_prs if str(p.get("created_at", "")).startswith(today))
    if open_count >= max_open:
        return f"{open_count} AI-authored PRs are already open (cap {max_open}, AI_PR_MAX_OPEN)"
    if today_count >= max_per_day:
        return f"{today_count} AI-authored PRs were already opened today (cap {max_per_day}, AI_PR_MAX_PER_DAY)"
    return None


def _content_sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _prepare_target_content(
    current_content: str,
    *,
    original_code: str,
    fix_code: str,
    replace_entire_file: bool,
    expected_base_sha256: str | None,
) -> str:
    """Produce PR content only when it is based on the reviewed source."""
    if expected_base_sha256:
        actual = _content_sha256(current_content)
        if actual != expected_base_sha256:
            raise RuntimeError(
                "target changed after proposal generation; regenerate the proposal against the current base"
            )
    if replace_entire_file:
        if not fix_code.strip():
            raise ValueError("full-file proposal is empty")
        return fix_code
    return _apply_patch(current_content, original_code, fix_code)


def _resolve_file_path(endpoint: str) -> str | None:
    """
    Map an API endpoint string to a source file path.

    Returns None if no mapping is found — the PR will include the raw
    endpoint name and the operator must apply the fix manually.
    """
    for prefix, path in _ENDPOINT_FILE_MAP.items():
        if endpoint.startswith(prefix):
            return path
    # Heuristic: /api/foo/bar → api/foo.py
    parts = endpoint.strip("/").split("/")
    if len(parts) >= 2 and parts[0] == "api":
        return f"api/{parts[1]}.py"
    return None


# ── GitHub API helpers ────────────────────────────────────────────────────────


def _headers() -> dict[str, str]:
    if not GITHUB_TOKEN:
        raise RuntimeError("GITHUB_TOKEN is not set. Configure it to enable the auto-heal PR pipeline.")
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _repo() -> str:
    """Return owner/repo, auto-detecting from git remote if not set."""
    if GITHUB_REPO:
        return GITHUB_REPO
    # Auto-detect from git remote
    try:
        import subprocess  # nosec B404 - list-form git call; no shell=True, no user input

        result = subprocess.run(  # nosec B603 B607 - list-form git call; no shell=True, no user input
            ["git", "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        url = result.stdout.strip()
        # https://github.com/owner/repo.git  or  git@github.com:owner/repo.git
        match = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
        if match:
            return match.group(1)
    except Exception as exc:
        logger.debug("Auto-detect repo failed: %s", exc)
    raise RuntimeError("GITHUB_REPO is not set and could not be auto-detected from git remote.")


async def _get_file(client: httpx.AsyncClient, repo: str, path: str) -> dict[str, Any] | None:
    """Fetch file metadata and content from GitHub. Returns None if not found."""
    url = f"{_GITHUB_API}/repos/{repo}/contents/{path}"
    resp = await client.get(url, headers=_headers(), params={"ref": GITHUB_BASE_BRANCH})
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json()


async def _get_branch_sha(client: httpx.AsyncClient, repo: str, branch: str) -> str:
    """Return the HEAD commit SHA of *branch*."""
    url = f"{_GITHUB_API}/repos/{repo}/git/ref/heads/{branch}"
    resp = await client.get(url, headers=_headers())
    resp.raise_for_status()
    return resp.json()["object"]["sha"]


async def _create_branch(client: httpx.AsyncClient, repo: str, branch: str, sha: str) -> None:
    """Create a new branch pointing at *sha*."""
    url = f"{_GITHUB_API}/repos/{repo}/git/refs"
    resp = await client.post(
        url,
        headers=_headers(),
        json={"ref": f"refs/heads/{branch}", "sha": sha},
    )
    if resp.status_code == 422:
        # Branch already exists — acceptable (idempotent retry)
        logger.warning("Branch %s already exists — reusing", branch)
        return
    resp.raise_for_status()


async def _commit_file(
    client: httpx.AsyncClient,
    repo: str,
    branch: str,
    path: str,
    content: str,
    message: str,
    file_sha: str | None,
) -> str:
    """Create or update a file on *branch*. Returns the new commit SHA."""
    url = f"{_GITHUB_API}/repos/{repo}/contents/{path}"
    encoded = base64.b64encode(content.encode()).decode()
    payload: dict[str, Any] = {
        "message": message,
        "content": encoded,
        "branch": branch,
    }
    if file_sha:
        payload["sha"] = file_sha
    resp = await client.put(url, headers=_headers(), json=payload)
    resp.raise_for_status()
    return resp.json()["commit"]["sha"]


async def _list_ai_prs(client: httpx.AsyncClient, repo: str) -> list[dict[str, Any]]:
    """The 100 most recently created PRs (any state), for the ADR 0062 caps."""
    url = f"{_GITHUB_API}/repos/{repo}/pulls"
    resp = await client.get(
        url,
        headers=_headers(),
        params={"state": "all", "sort": "created", "direction": "desc", "per_page": 100},
    )
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list):
        raise RuntimeError("unexpected pulls listing")
    return data


async def _create_pr(
    client: httpx.AsyncClient,
    repo: str,
    head: str,
    base: str,
    title: str,
    body: str,
    draft: bool = True,
) -> dict[str, Any]:
    """Open a pull request. Returns the PR object. AI-authored PRs are drafts."""
    url = f"{_GITHUB_API}/repos/{repo}/pulls"
    resp = await client.post(
        url,
        headers=_headers(),
        json={
            "title": title,
            "head": head,
            "base": base,
            "body": body,
            "draft": bool(draft),
        },
    )
    resp.raise_for_status()
    return resp.json()


async def _add_label(client: httpx.AsyncClient, repo: str, pr_number: int, label: str) -> None:
    """Add a label to a PR (creates the label if it doesn't exist)."""
    # Ensure label exists
    label_url = f"{_GITHUB_API}/repos/{repo}/labels"
    await client.post(
        label_url,
        headers=_headers(),
        json={"name": label, "color": "e11d48", "description": "LLM auto-heal fix"},
    )
    # Apply to PR
    issues_url = f"{_GITHUB_API}/repos/{repo}/issues/{pr_number}/labels"
    await client.post(issues_url, headers=_headers(), json={"labels": [label]})


# ── Patch application ─────────────────────────────────────────────────────────


def _apply_patch(original_content: str, original_snippet: str, fix_snippet: str) -> str:
    """
    Replace *original_snippet* with *fix_snippet* in *original_content*.

    Falls back to appending the fix as a comment block if the snippet
    is not found verbatim (e.g. the file has changed since the scan).
    """
    if original_snippet and original_snippet in original_content:
        return original_content.replace(original_snippet, fix_snippet, 1)

    # Snippet not found — append as a clearly marked block for manual review
    logger.warning("Auto-heal: original snippet not found verbatim — appending fix as comment block")
    separator = "\n\n" + "#" * 72 + "\n"
    note = (
        "# AUTO-HEAL FIX (snippet not found verbatim — apply manually)\n"
        "# Original snippet:\n"
        + textwrap.indent(original_snippet or "(not provided)", "# ")
        + "\n# Suggested fix:\n"
        + textwrap.indent(fix_snippet or "(not provided)", "# ")
        + "\n"
        + "#" * 72
        + "\n"
    )
    return original_content + separator + note


# ── PR body builder ───────────────────────────────────────────────────────────


def _build_pr_body(
    endpoint: str,
    file_path: str | None,
    original: str,
    fix: str,
    approved_by: str,
    ts: str,
    run_id: str | None = None,
    diff_sha256: str = "",
) -> str:
    return textwrap.dedent(f"""\
        > **AI-authored. NOT REVIEWED.** A model wrote this change. Nothing
        > merges or runs it; a human must review it first (ADR 0062).
        >
        > run_id: {run_id or "not recorded"}
        > proposed content sha256: `{diff_sha256 or "not computed"}`

        ## Auto-Heal Fix

        **Endpoint:** `{endpoint}`
        **File:** `{file_path or "unknown — apply manually"}`
        **Approved by:** {approved_by}
        **Generated at:** {ts}

        ### Vulnerability (original code)

        ```python
        {original}
        ```

        ### LLM Fix

        ```python
        {fix}
        ```

        ---

        > This PR was generated automatically by HOPEFXBrain auto-heal.
        > Review the diff carefully before merging. The LLM fix is a
        > starting point — validate against the full security context.

        **Checklist before merge:**
        - [ ] Fix does not introduce new vulnerabilities
        - [ ] Auth/rate-limit logic is correct
        - [ ] Tests pass (CI must be green)
        - [ ] Reviewed by a second engineer
    """)


# ── Public entry point ────────────────────────────────────────────────────────


class GitHubPRPublisher:
    """
    Publishes LLM-generated security fixes as GitHub Pull Requests.

    Usage::

        publisher = GitHubPRPublisher()
        result = await publisher.publish(
            endpoint="/api/auth/login",
            original_code="...",
            fix_code="...",
            approved_by="admin@hopefx.io",
        )
        logger.info(result["pr_url"])
    """

    async def publish(
        self,
        endpoint: str,
        original_code: str,
        fix_code: str,
        approved_by: str = "dashboard",
        fix_ts: str | None = None,
        target_file: str | None = None,
        replace_entire_file: bool = False,
        expected_base_sha256: str | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Create a branch, commit the fix, and open a GitHub PR.

        Returns a dict with keys:
          pr_url      — HTML URL of the opened PR
          pr_number   — PR number
          branch      — Branch name created
          file_path   — Source file patched (or None)
          status      — "created" | "refused" | "error"
          diff_sha256 — sha256 of the proposed file content (when created)
          error       — Error message (only present when status == "error")
        """
        if not GITHUB_TOKEN:
            return {
                "status": "error",
                "error": "GITHUB_TOKEN not configured — PR pipeline disabled",
            }

        ts_str = fix_ts or datetime.now(UTC).isoformat()
        slug = re.sub(r"[^a-z0-9]+", "-", endpoint.lower().strip("/"))[:40]
        ts_tag = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        branch_name = f"auto-heal/{ts_tag}-{slug}"

        try:
            file_path = _safe_target_file(target_file) if target_file else _resolve_file_path(endpoint)
        except ValueError as exc:
            return {"status": "refused", "error": str(exc)}

        # ADR 0062 condition 1 and 5: refuse protected, workflow, hook and
        # settings paths before anything touches GitHub. A proposal with no
        # resolvable file lands under security/patches/, which is protected.
        refusal = _path_refusal(file_path or f"security/patches/{ts_tag}-{slug}.py")
        if refusal:
            logger.warning("Auto-heal PR refused: %s", refusal)
            return {"status": "refused", "error": refusal, "file_path": file_path}

        try:
            max_open = _cap_from_env("AI_PR_MAX_OPEN", _DEFAULT_MAX_OPEN)
            max_per_day = _cap_from_env("AI_PR_MAX_PER_DAY", _DEFAULT_MAX_PER_DAY)
        except ValueError:
            return {
                "status": "refused",
                "error": "AI_PR_MAX_OPEN / AI_PR_MAX_PER_DAY is not a non-negative integer; refusing (ADR 0062)",
            }

        try:
            repo = _repo()
        except RuntimeError as exc:
            logger.error("GitHub PR publisher repo config error: %s", exc)
            return {"status": "error", "error": "GitHub repository not configured — check server logs"}

        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            try:
                # 0. ADR 0062 condition 4: cap open and per-day AI-authored PRs.
                # An unanswerable cap is a refusal, not a pass.
                try:
                    recent = await _list_ai_prs(client, repo)
                except Exception as cap_exc:
                    logger.warning("Auto-heal PR refused: cap check failed (%s)", type(cap_exc).__name__)
                    return {
                        "status": "refused",
                        "error": "could not count open AI-authored PRs; refusing rather than exceeding the cap (ADR 0062)",
                    }
                cap_refusal = _cap_refusal(
                    recent,
                    max_open=max_open,
                    max_per_day=max_per_day,
                    today=datetime.now(UTC).strftime("%Y-%m-%d"),
                )
                if cap_refusal:
                    logger.warning("Auto-heal PR refused: %s", cap_refusal)
                    return {"status": "refused", "error": cap_refusal}

                # 1. Get base branch HEAD SHA
                base_sha = await _get_branch_sha(client, repo, GITHUB_BASE_BRANCH)

                # 2. Resolve and validate the exact content against the base
                # branch BEFORE creating a branch. AI full-file proposals carry
                # a sha256 of the source humans reviewed; if that source changed,
                # the proposal is stale and must be regenerated.
                file_sha: str | None = None
                patched_content: str

                if file_path:
                    file_data = await _get_file(client, repo, file_path)
                    if file_data:
                        raw_bytes = base64.b64decode(file_data["content"])
                        current_content = raw_bytes.decode("utf-8", errors="strict")
                        file_sha = file_data["sha"]
                        patched_content = _prepare_target_content(
                            current_content,
                            original_code=original_code,
                            fix_code=fix_code,
                            replace_entire_file=replace_entire_file,
                            expected_base_sha256=expected_base_sha256,
                        )
                    elif target_file:
                        return {
                            "status": "error",
                            "error": f"Explicit target file {file_path!r} does not exist on the GitHub base branch",
                        }
                    else:
                        patched_content = fix_code
                        logger.warning("Auto-heal: %s not found on GitHub — creating new file", file_path)
                else:
                    file_path = f"security/patches/{ts_tag}-{slug}.py"
                    patched_content = (
                        f"# Auto-heal patch for endpoint: {endpoint}\n# Generated: {ts_str}\n\n{fix_code}\n"
                    )

                # The vault decides on the final path too (a new file is
                # created under security/patches/ when nothing resolved).
                late_refusal = _path_refusal(file_path)
                if late_refusal:
                    return {"status": "refused", "error": late_refusal, "file_path": file_path}
                diff_sha256 = _content_sha256(patched_content)

                # 3. Only now create the feature branch.
                await _create_branch(client, repo, branch_name, base_sha)

                # 4. Commit the patched file
                commit_message = (
                    f"fix(auto-heal): security patch for {endpoint}\n\n"
                    f"LLM-generated fix approved by {approved_by} at {ts_str}.\n"
                    f"Resolves vulnerability detected by HOPEFXBrain scan.\n\n"
                    f"Co-authored-by: HOPEFXBrain <no-reply@hopefx.io>"
                )
                await _commit_file(
                    client,
                    repo,
                    branch_name,
                    file_path,
                    patched_content,
                    commit_message,
                    file_sha,
                )

                # 5. Open PR
                pr_title = f"fix(auto-heal): security patch for {endpoint}"
                pr_body = _build_pr_body(
                    endpoint,
                    file_path,
                    original_code,
                    fix_code,
                    approved_by,
                    ts_str,
                    run_id=run_id,
                    diff_sha256=diff_sha256,
                )
                pr = await _create_pr(client, repo, branch_name, GITHUB_BASE_BRANCH, pr_title, pr_body, draft=True)

                # 6. Label the PR: always "ai-authored", plus the configured label.
                for label in dict.fromkeys(name for name in (AI_AUTHORED_LABEL, GITHUB_PR_LABEL) if name):
                    try:
                        await _add_label(client, repo, pr["number"], label)
                    except Exception as label_exc:
                        logger.warning("Failed to add PR label %s: %s", label, type(label_exc).__name__)

                logger.info(
                    "Auto-heal PR created: #%d %s branch=%s file=%s",
                    pr["number"],
                    pr["html_url"],
                    branch_name,
                    file_path,
                )

                return {
                    "status": "created",
                    "pr_url": pr["html_url"],
                    "pr_number": pr["number"],
                    "branch": branch_name,
                    "file_path": file_path,
                    "diff_sha256": diff_sha256,
                }

            except httpx.HTTPStatusError as exc:
                error_body = exc.response.text[:500]
                logger.error(
                    "Auto-heal PR failed: HTTP %d — %s",
                    exc.response.status_code,
                    error_body,
                )
                return {
                    "status": "error",
                    "error": f"GitHub API error {exc.response.status_code}: {error_body}",
                }
            except Exception:
                logger.exception("Auto-heal PR failed")
                return {"status": "error", "error": "PR creation failed — check server logs"}


# ── Module-level singleton ────────────────────────────────────────────────────

_publisher: GitHubPRPublisher | None = None


def get_pr_publisher() -> GitHubPRPublisher:
    """Return the module-level GitHubPRPublisher singleton."""
    global _publisher
    if _publisher is None:
        _publisher = GitHubPRPublisher()
    return _publisher
