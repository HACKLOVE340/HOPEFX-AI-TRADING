# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""``fetch_assistant_gguf.py --private-hf``: the server pulls the owner's fine-tune and verifies it.

The pin (repo, 40-hex revision, file, sha256, size) and the read token come from the server's
environment. A sha256 mismatch is refused and leaves no file behind; the token is sent only to
huggingface.co and never appears in an error. The HTTP layer is faked: nothing is downloaded.
"""

from __future__ import annotations

import hashlib
import urllib.error
import urllib.request

import pytest

from scripts import fetch_assistant_gguf as fa

TOKEN = "hf_FAKEreadTOKEN0987654321abcd"  # pragma: allowlist secret
GGUF_NAME = "hopefx-assistant-S-q4_k_m.gguf"
GGUF = b"GGUF" + b"\x01" * 128
MODELFILE = f"FROM ./{GGUF_NAME}\nTEMPLATE x\n".encode()


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _env(**over):
    env = {
        "HOPEFX_ASSISTANT_HF_REPO": "owner/hopefx-assistant",
        "HOPEFX_ASSISTANT_HF_REVISION": "c" * 40,
        "HOPEFX_ASSISTANT_GGUF_FILE": GGUF_NAME,
        "HOPEFX_ASSISTANT_GGUF_SHA256": _sha(GGUF),
        "HOPEFX_ASSISTANT_GGUF_SIZE": str(len(GGUF)),
        "HOPEFX_ASSISTANT_MODELFILE_SHA256": _sha(MODELFILE),
        fa.TOKEN_ENV: TOKEN,
    }
    env.update(over)
    return env


def _factory(bodies: dict[str, bytes], seen: list):
    def factory(token):
        seen.append(("token", token))

        def opener(url, timeout):
            seen.append(("url", url))
            name = url.rsplit("/", 1)[1]
            yield bodies[name]

        return opener

    return factory


def _run(tmp_path, env, bodies, seen=None, created=None):
    seen = [] if seen is None else seen
    created = [] if created is None else created
    return fa.run_private(
        env=env, directory=tmp_path, opener_factory=_factory(bodies, seen),
        creator=lambda mf, name: created.append((mf, name)), free_bytes=lambda _: 1 << 40,
    )  # fmt: skip


def _files(tmp_path):
    return sorted(p.name for p in tmp_path.rglob("*") if p.is_file())


def test_a_verified_pull_loads_into_ollama_from_the_pinned_revision(tmp_path):
    seen, created = [], []
    out = _run(tmp_path, _env(), {GGUF_NAME: GGUF, "Modelfile": MODELFILE}, seen, created)
    assert out == f"LOCAL_MODEL_NAMES={fa.PRIVATE_OLLAMA_NAME},llama3"
    urls = [u for k, u in seen if k == "url"]
    assert urls and all(
        u.startswith(f"https://huggingface.co/owner/hopefx-assistant/resolve/{'c' * 40}/") for u in urls
    )
    ((mf, name),) = created
    assert name == fa.PRIVATE_OLLAMA_NAME and (mf.parent / GGUF_NAME).read_bytes() == GGUF


def test_a_gguf_sha_mismatch_is_refused_and_leaves_no_gguf(tmp_path):
    created: list = []
    with pytest.raises(fa.PrivatePinError, match="sha256"):
        _run(tmp_path, _env(), {GGUF_NAME: GGUF[:-1] + b"X", "Modelfile": MODELFILE}, created=created)
    assert created == []
    assert not any(n.endswith(".gguf") or n.endswith(".part") for n in _files(tmp_path))


def test_a_modelfile_that_reads_another_gguf_is_refused_and_deleted(tmp_path):
    other = b"FROM ./evil.gguf\n"
    with pytest.raises(fa.PrivatePinError, match="Modelfile"):
        _run(tmp_path, _env(HOPEFX_ASSISTANT_MODELFILE_SHA256=_sha(other)), {GGUF_NAME: GGUF, "Modelfile": other})
    assert _files(tmp_path) == []


def test_a_pinned_file_without_the_gguf_header_is_deleted(tmp_path):
    fake = b"NOPE" + b"\0" * 16
    env = _env(HOPEFX_ASSISTANT_GGUF_SHA256=_sha(fake), HOPEFX_ASSISTANT_GGUF_SIZE=str(len(fake)))
    with pytest.raises(fa.PrivatePinError, match="magic"):
        _run(tmp_path, env, {GGUF_NAME: fake, "Modelfile": MODELFILE})
    assert not any(n.endswith(".gguf") for n in _files(tmp_path))


def test_an_oversized_download_is_cut_off_and_removed(tmp_path):
    with pytest.raises(fa.PrivatePinError, match="size"):
        _run(tmp_path, _env(), {GGUF_NAME: GGUF + b"more", "Modelfile": MODELFILE})
    assert not any(n.endswith(".part") or n.endswith(".gguf") for n in _files(tmp_path))


@pytest.mark.parametrize(
    "override",
    [{"HOPEFX_ASSISTANT_HF_REVISION": "main"}, {"HOPEFX_ASSISTANT_GGUF_SHA256": ""},
     {"HOPEFX_ASSISTANT_HF_REPO": "no-slash"}, {"HOPEFX_ASSISTANT_GGUF_FILE": "../x.gguf"},
     {"HOPEFX_ASSISTANT_GGUF_SIZE": "0"}],
)  # fmt: skip
def test_a_missing_or_malformed_pin_downloads_nothing(tmp_path, override):
    seen: list = []
    with pytest.raises(fa.PrivatePinError):
        _run(tmp_path, _env(**override), {GGUF_NAME: GGUF, "Modelfile": MODELFILE}, seen)
    assert seen == []


def test_no_token_downloads_nothing(tmp_path):
    seen: list = []
    with pytest.raises(fa.PrivatePinError, match=fa.TOKEN_ENV):
        _run(tmp_path, _env(**{fa.TOKEN_ENV: ""}), {}, seen)
    assert seen == []


def test_an_http_error_is_refused_without_the_token(tmp_path):
    def factory(token):
        def opener(url, timeout):
            raise urllib.error.URLError(f"401 for {url} using {token}")
            yield b""  # pragma: no cover

        return opener

    with pytest.raises(fa.PrivatePinError) as exc:
        fa.run_private(env=_env(), directory=tmp_path, opener_factory=factory, creator=lambda *a: None,
                       free_bytes=lambda _: 1 << 40)  # fmt: skip
    assert TOKEN not in str(exc.value) and "[redacted]" in str(exc.value)
    assert _files(tmp_path) == []


def test_the_token_goes_only_to_huggingface_and_not_to_a_redirect(monkeypatch):
    with pytest.raises(fa.PrivatePinError):
        next(fa.authed_opener(TOKEN)("https://evil.example/x", 5))
    sent = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return b""

    def fake_urlopen(req, timeout):
        sent["auth"] = req.get_header("Authorization")
        sent["unredirected"] = "Authorization" in req.unredirected_hdrs
        sent["redirect_copy"] = req.headers.get("Authorization")
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    list(fa.authed_opener(TOKEN)("https://huggingface.co/owner/r/resolve/" + "c" * 40 + "/Modelfile", 5))
    assert sent == {"auth": f"Bearer {TOKEN}", "unredirected": True, "redirect_copy": None}
