"""BOPS parity row 13: a secret must not reach the model.

The parity register's own words for this row were *"`core/secrets_manager.py`
exists. Not verified against the 'no model sees them' claim"*, and its next step
was "add a test that proves it". That is this file, plus the guard it tests.

`ModelRequest.__post_init__` is the single choke point every text call to every
provider passes through, so the check lives there and fails closed: a prompt that
carries a credential raises, and nothing is sent.

Two mechanisms, because they catch different things:

* **shape** — a key pasted in by hand, or one loaded from a config file that this
  process never stored in the vault, is still recognisable;
* **value** — every value the secrets manager holds is searched for, because a
  credential with no recognisable shape is still a credential.

The refusal must not repeat the secret: a refusal that echoes it has moved it into
the log rather than out of the prompt.
"""

from __future__ import annotations

import pytest

from ai.gateway.client import ModelRequest
from ai.gateway.credential_guard import CredentialInPrompt, assert_no_credentials, credentials_in

pytestmark = pytest.mark.unit


def _request(prompt: str) -> ModelRequest:
    return ModelRequest(role="reasoning", prompt=prompt)


@pytest.mark.parametrize(
    "prompt,label",
    [
        ("here is my key sk-ant-api03-abcdefghijklmnopqrstuvwxyz", "anthropic-or-openai-key"),
        ("token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "github-token"),
        ("aws AKIAIOSFODNN7EXAMPLE", "aws-access-key"),
        ("slack xoxb-123456789012-abcdefghijkl", "slack-token"),
        ("bot 123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw", "telegram-bot-token"),
        ("-----BEGIN RSA PRIVATE KEY-----", "private-key-block"),
        ("db postgresql://hopefx:hunter2pass@db:5432/hopefx", "connection-string-with-password"),
        ("Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123", "bearer-credential"),
    ],
)
def test_a_prompt_carrying_a_credential_is_refused(prompt, label):
    assert label in credentials_in(prompt)
    with pytest.raises(CredentialInPrompt) as refused:
        _request(prompt)
    assert label in str(refused.value)


def test_an_ordinary_prompt_is_not_refused():
    """The control. If this failed, the guard would be switched off within a day."""
    request = _request("what is the risk on the open gold position, and is the regime trending?")
    assert request.prompt


def test_the_refusal_does_not_repeat_the_secret(caplog):
    secret = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz"
    with pytest.raises(CredentialInPrompt) as refused:
        _request(f"use {secret} to answer")
    assert secret not in str(refused.value), "the refusal echoed the credential"


def _poison_vault(monkeypatch, values: dict[str, str]) -> None:
    import core.secrets_manager as sm

    manager = sm.secrets
    monkeypatch.setattr(manager, "_cache", dict(values), raising=False)


def test_a_configured_secret_value_is_caught_without_a_pattern(monkeypatch):
    """A credential with no recognisable shape is still a credential."""
    _poison_vault(monkeypatch, {"MY_ODD_CREDENTIAL": "zzz-totally-unrecognisable-1"})

    assert "configured-secret-value" in credentials_in("the value is zzz-totally-unrecognisable-1")
    with pytest.raises(CredentialInPrompt):
        _request("the value is zzz-totally-unrecognisable-1")


def test_a_short_secret_value_is_not_scanned_as_a_literal(monkeypatch):
    """A three-character 'secret' matches ordinary prose and would disable the guard."""
    _poison_vault(monkeypatch, {"SHORT": "abc"})

    assert credentials_in("abcdef is not a credential") == ()


def test_the_guard_is_idempotent_and_reports_each_label_once():
    prompt = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz and AKIAIOSFODNN7EXAMPLE"
    labels = credentials_in(prompt)
    assert labels.count("anthropic-or-openai-key") == 1
    assert "aws-access-key" in labels


def test_an_empty_prompt_is_the_prompt_error_not_a_credential_error():
    with pytest.raises(ValueError, match="needs a prompt"):
        _request("   ")


def test_assert_no_credentials_passes_a_clean_string():
    assert_no_credentials("gold is at 2,410 with the regime trending")
