import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from core.email_webhook import _verify_sendgrid_signature


def _public_key_b64(public_key) -> str:
    der = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(der).decode("ascii")


def test_sendgrid_signature_accepts_valid_ecdsa_signature() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    payload = b'{"event":"delivered"}'
    timestamp = "1735689600"
    signature = private_key.sign(
        timestamp.encode() + payload,
        ec.ECDSA(hashes.SHA256()),
    )

    assert _verify_sendgrid_signature(
        _public_key_b64(private_key.public_key()),
        payload,
        base64.b64encode(signature).decode("ascii"),
        timestamp,
    )


def test_sendgrid_signature_rejects_non_elliptic_curve_public_key() -> None:
    public_key = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()

    assert not _verify_sendgrid_signature(_public_key_b64(public_key), b"payload", "", "1")


def test_sendgrid_signature_rejects_invalid_signature() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())

    assert not _verify_sendgrid_signature(
        _public_key_b64(private_key.public_key()),
        b"payload",
        base64.b64encode(b"invalid signature").decode("ascii"),
        "1",
    )
