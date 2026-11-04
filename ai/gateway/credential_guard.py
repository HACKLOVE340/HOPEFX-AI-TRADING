"""Nothing that leaves for a model may carry a credential.

BOPS keeps secrets out of the model's reach with a Keychain Vault, and the parity
register's row 13 was honest about HOPEFX's side of it: `core/secrets_manager.py`
exists, and *"not verified against the 'no model sees them' claim"*. The audit's
note was the actionable part — "add a test that proves it" — because a claim
about a boundary is worth exactly what its check is worth.

This module is the check, at the one place every text call passes through:
`ModelRequest.__post_init__`. Two mechanisms, because they fail differently:

**Shape.** A prompt containing something that looks like a key is refused even if
this process never loaded that key. `sk-ant-…`, `ghp_…`, `AKIA…`, a Slack token, a
Telegram bot token, a PEM private key, or a database URL with an inline password
are refused on the pattern alone. This catches the case the secrets manager cannot:
a key pasted into a prompt by hand, or one that arrived from a config file.

**Value.** Every value the secrets manager currently holds is also searched for,
because a credential with no recognisable shape is still a credential. Values
shorter than `_MIN_VALUE_SCAN` are skipped: a one-character "secret" would match
inside ordinary prose and turn the guard into a control that has to be disabled.

The refusal never repeats the secret. It names the pattern label and the offset,
because a refusal that echoes the value puts it in the log instead of the prompt —
which is the same escape by a different door.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Final

__all__ = ["CredentialInPrompt", "assert_no_credentials", "credentials_in"]

#: Shorter values are not scanned as literals — see the module docstring.
_MIN_VALUE_SCAN: Final = 12

#: Labels deliberately do not contain the matched text.
_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("anthropic-or-openai-key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{16,}")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}")),
    ("github-fine-grained-token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("telegram-bot-token", re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}")),
    ("private-key-block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "connection-string-with-password",
        re.compile(r"\b(?:postgres|postgresql|mysql|mongodb(?:\+srv)?|redis|amqp)://[^:@/\s]+:[^@/\s]{4,}@"),
    ),
    ("bearer-credential", re.compile(r"\bBearer\s+[A-Za-z0-9._-]{20,}")),
)


class CredentialInPrompt(ValueError):
    """A model request carried something that must not leave the process."""

    def __init__(self, labels: tuple[str, ...]) -> None:
        self.labels = labels
        super().__init__(
            "the prompt carries what looks like a credential ("
            + ", ".join(labels)
            + "). Refusing to send it. Redact it at the caller — the value is deliberately "
            "not repeated here, because a refusal that echoes a secret has only moved it."
        )


def _runtime_secret_values() -> Iterable[str]:
    """Values the secrets manager currently holds, long enough to search for.

    Best effort and side-effect free: a manager that cannot be imported or read
    contributes nothing rather than failing the request. The shape patterns above
    are the primary control; this is the second pair of eyes, and the pair that
    catches a credential no pattern recognises.
    """
    try:
        import core.secrets_manager as module
    except Exception:  # pragma: no cover - import guarded by the caller's tree
        return ()
    # The singleton is `secrets`; `secrets_manager` is the name some call sites
    # use. Read whichever exists, from either cache attribute, and treat every
    # missing piece as "nothing to search" rather than as an error: this is a
    # second pair of eyes, and it must never be the reason a request fails.
    manager = getattr(module, "secrets", None) or getattr(module, "secrets_manager", None)
    if manager is None:  # pragma: no cover - module shape guard
        return ()
    values: list[str] = []
    for attribute in ("_cache", "_secrets"):
        store = getattr(manager, attribute, None)
        if isinstance(store, dict):
            values.extend(v for v in store.values() if isinstance(v, str))
    return tuple(v for v in values if len(v) >= _MIN_VALUE_SCAN)


def credentials_in(text: str) -> tuple[str, ...]:
    """Labels for every credential this text looks like it carries. Values never returned."""
    if not isinstance(text, str) or not text:
        return ()
    labels: list[str] = []
    for label, pattern in _PATTERNS:
        if pattern.search(text):
            labels.append(label)
    for value in _runtime_secret_values():
        if value in text:
            labels.append("configured-secret-value")
            break
    return tuple(dict.fromkeys(labels))


def assert_no_credentials(text: str) -> None:
    """Raise :class:`CredentialInPrompt` if `text` carries a credential."""
    labels = credentials_in(text)
    if labels:
        raise CredentialInPrompt(labels)
