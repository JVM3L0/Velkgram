"""VAPID key pair generation for Web Push."""

from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid.utils import b64urlencode


def generate_vapid_keys() -> tuple[str, str]:
    """A fresh (private, public) pair, both base64url on one line.

    The private key is the raw 32-byte value (pywebpush accepts it as is). The public key is
    the uncompressed point, which is what browsers expect as `applicationServerKey`.
    """
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_numbers()
    private = key.private_numbers().private_value.to_bytes(32)
    public = b"\x04" + point.x.to_bytes(32) + point.y.to_bytes(32)
    return b64urlencode(private), b64urlencode(public)
