#!/usr/bin/env bash
# scripts/check_secrets.sh
# Pre-commit guard: block commits containing plaintext credentials.
#
# Skips:
#   - Lines with # pragma: allowlist secret
#   - Lines with env var references: ${VAR}, $VAR, ${{ secrets.X }}
#   - Lines with angle-bracket placeholders: <BASE64_ENCODED_...>
#   - Lines with empty values: KEY: ""
#   - Known placeholder words: changeme, placeholder, example, etc.
#   - Template/example files: *.example.yaml, k8s-secrets.yaml, secrets.example.*
#   - Comment lines
#   - Source files: .py .js .mjs .cjs .jsx .ts .tsx .sh (detect-secrets covers these)
#
# On that last exclusion, because it looks like a hole and is not one. This gate
# matches CREDENTIAL KEY NAMES — PASSWORD, API_KEY, SECRET_KEY — which is the
# right test for a YAML config and the wrong one for source, where those words
# are field names, type members and component names. It fires on
# `smtp_password: ''` (an empty form field), on `has_api_key: boolean` (a type
# declaration) and on `const ForgotPassword: React.FC` (a component).
#
# `.py`, `.js`, `.ts` and `.sh` were excluded for exactly that reason and
# `.jsx`/`.tsx` were missed — `\.ts$` is anchored and does not match `.tsx`. The
# gap went unnoticed while the hook used `types: [yaml], pass_filenames: false`,
# so it only ran when a YAML file was staged, and nobody had staged a YAML
# change alongside a hundred TSX files until 2026-09-15.
#
# The compensating control is real and stronger: the `detect-secrets` hook runs
# on every commit over the whole tree, including `.tsx` (its own exclusion list
# does not mention them, and a .tsx entry is already in `.secrets.baseline`),
# and it scores ENTROPY rather than matching key names — so an actual secret in
# a component is caught by the scanner built to catch it, while this gate stops
# reporting React components as credentials.
#
# Usage:
#   bash scripts/check_secrets.sh          # scan staged files only
#   bash scripts/check_secrets.sh --all    # scan entire working tree

set -euo pipefail

RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

SCAN_ALL=false
[[ "${1:-}" == "--all" ]] && SCAN_ALL=true

# File path patterns to always exclude
EXCLUDE_PATH_PATTERNS=(
    '\.env\.example'
    '\.secrets\.baseline'
    'check_secrets\.sh'
    'CHANGELOG'
    '\.md$'
    '\.txt$'
    '\.py$'
    '\.js$'
    '\.mjs$'
    '\.cjs$'
    '\.jsx$'
    '\.ts$'
    '\.tsx$'
    '\.sh$'
    'node_modules'
    '__pycache__'
    '\.git/'
    'secrets\.example\.'
    'k8s-secrets\.yaml$'
    '\.example\.yaml$'
    '\.example\.yml$'
    'values\.yaml$'
    # Vendored upstream skills, kept verbatim (see .claude/skills/README.md).
    '\.claude/skills/_vendor/'
)

# Credential key names to check
CRED_KEYS='(PASSWORD|PASSWD|API_KEY|API_SECRET|SECRET_KEY|ACCESS_TOKEN|AUTH_TOKEN|PRIVATE_KEY|ENCRYPTION_KEY|JWT_SECRET|WEBHOOK_SECRET|BOT_TOKEN|CLIENT_SECRET)'

found=0

is_excluded() {
    local file="$1"
    for pat in "${EXCLUDE_PATH_PATTERNS[@]}"; do
        if echo "$file" | grep -qE "$pat"; then
            return 0
        fi
    done
    return 1
}

# The formats this gate exists for. In them an unquoted value is the literal,
# so the identifier-reference skip in scan_content never applies to them.
is_config_format() {
    echo "$1" | grep -qiE '\.(ya?ml|env|ini|cfg|conf)$|(^|/)\.env(\.[^/]*)?$'
}

scan_content() {
    local file="$1"
    local content="$2"

    is_excluded "$file" && return 0

    # Filter once per file instead of spawning grep/sed pipelines for every
    # non-candidate line. Keep the index blob's actual line numbers.
    local candidates status=0
    candidates=$(printf '%s\n' "$content" | grep -niE "${CRED_KEYS}[[:space:]]*[=:][[:space:]]*.+") || status=$?
    [[ "$status" -eq 1 ]] && return 0
    if [[ "$status" -gt 1 ]]; then
        echo "check_secrets: could not inspect $file" >&2
        exit 2
    fi
    local line_num line
    while IFS=: read -r line_num line; do

        # Skip blank lines
        [[ -z "$line" ]] && continue
        # Skip comment lines
        echo "$line" | grep -qE '^\s*#' && continue
        # Skip lines with pragma allowlist
        echo "$line" | grep -qE 'pragma:\s*allowlist\s*secret' && continue

        # Only check lines that have a credential key
        echo "$line" | grep -qiE "${CRED_KEYS}[[:space:]]*[=:][[:space:]]*.+" || continue

        # Skip env var references
        echo "$line" | grep -qE '\$\{|\$[A-Za-z_]' && continue
        # Skip GitHub Actions secrets
        echo "$line" | grep -qE '\$\{\{' && continue
        # Skip angle-bracket placeholders
        echo "$line" | grep -qE '<[A-Z_]' && continue
        # Skip empty values (KEY: "" or KEY: '')
        echo "$line" | grep -qE "[=:][[:space:]]*(\"\"[[:space:]]*$|''[[:space:]]*$|[[:space:]]*$)" && continue
        # Skip structural references — these are never a literal credential.
        echo "$line" | grep -qE '(secretKeyRef|valueFrom|configMapKeyRef)' && continue

        # Skip known safe placeholder values.
        #
        # Anchored to the VALUE, not matched anywhere in the line. The previous
        # version searched the whole line for 'xxx', 'none', 'null' and 'TBD' as
        # substrings, so a genuine credential that happened to contain one was
        # silently skipped:
        #
        #   - an api-key value beginning 'Sxxx' followed by 20 random
        #     characters was skipped because it contains 'xxx'
        #   - a db-password value beginning 'none' followed by 16 random
        #     characters was skipped because it contains 'none'
        #
        # Both were verified to pass the old check. Long, unambiguous words
        # (placeholder, example, changeme, your-) stay substring matches because
        # they do not occur inside real credentials by accident; the short
        # ambiguous ones must now be the entire value.
        value=$(echo "$line" | sed -E 's/^[^=:]*[=:][[:space:]]*//; s/[[:space:]]*#.*$//; s/^["'"'"']//; s/["'"'"'][[:space:]]*$//; s/[[:space:]]*$//')
        echo "$line" | grep -qiE '(placeholder|example|changeme|change_me|replace_me|your[-_]|ci-placeholder|ci-test)' && continue
        echo "$value" | grep -qiE '^(x+|n/?a|none|null|nil|tbd|todo|secret|password|token|key|dummy|fake|test|redacted|\*+|\.\.\.)$' && continue

        # Skip an identifier REFERENCE, but only outside the config formats.
        #
        # A diff saved as .patch is scanned here (it is not excluded), and a
        # reformatted call such as `secret_key=self._secret_key,` names the
        # credential by attribute: there is no value on the line to leak. That
        # false positive kept a format-only patch out of the repository on
        # 2026-12-04 (tests/unit/test_check_secrets_injections.py,
        # TestAnIdentifierReferenceIsNotACredential).
        #
        # In yaml / env / ini / cfg / conf an unquoted value IS the literal
        # (`DB_PASSWORD=hunter2hunter2`, `PASSWORD = Hunter.Pass`), so those
        # formats never reach this skip. Elsewhere the RAW value (quotes kept)
        # must be either an unquoted dotted attribute path, or the keyword
        # passed through under its own name (`secret_key=secret_key,`); one
        # trailing `,` or `)` is allowed. A quote, a space, a call or a literal
        # fallback (`self._k or "sk_..."`) all fail the match and stay blocked.
        if ! is_config_format "$file"; then
            raw=$(echo "$line" | sed -E 's/^[^=:]*[=:][[:space:]]*//; s/[[:space:]]*#.*$//; s/[[:space:]]*$//; s/[,)]+$//')
            key=$(echo "$line" | sed -E 's/^[-+ ]?[[:space:]]*//; s/[[:space:]]*[=:].*$//')
            echo "$raw" | grep -qE '^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$' && continue
            [[ -n "$raw" && "${raw,,}" == "${key,,}" ]] && continue
        fi

        echo -e "${RED}[BLOCKED]${NC} ${YELLOW}${file}:${line_num}${NC}: credential-shaped value [redacted]"
        found=1

    done <<< "$candidates"
}

if $SCAN_ALL; then
    while IFS= read -r -d '' file; do
        [[ -f "$file" ]] || continue
        content=$(cat "$file" 2>/dev/null || true)
        scan_content "$file" "$content"
    done < <(find . -type f \( \
        -name "*.yml" -o -name "*.yaml" -o \
        -name "*.env" -o -name "*.cfg" -o \
        -name "*.ini" -o -name "*.conf" \
    \) -not -path "./.git/*" -print0)
else
    while IFS= read -r -d '' file; do
        # The committed bytes are in the index, not the current worktree. A
        # staged credential must stay blocked if its worktree copy is removed.
        if ! content=$(git show ":$file" 2>/dev/null); then
            echo "check_secrets: cannot read staged blob: $file" >&2
            exit 2
        fi
        scan_content "$file" "$content"
    done < <(git diff --cached --name-only --diff-filter=ACMR -z)
fi

if [[ $found -ne 0 ]]; then
    echo -e "\n${RED}Commit blocked: plaintext credentials detected.${NC}"
    echo "Replace with environment variable references: \${VAR_NAME}"
    echo "Add '# pragma: allowlist secret' to suppress known-safe CI test values."
    echo "See .env.example for the template."
    exit 1
fi

echo "check_secrets: OK — no plaintext credentials found"
exit 0
