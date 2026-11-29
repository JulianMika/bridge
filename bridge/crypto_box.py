"""Password hashing and key wrapping for company accounts.

Passwords are stored only as a salted scrypt hash (hashlib, RFC 7914 interactive
parameters N=2^14, r=8, p=1). Private keys are sealed with a second scrypt-derived
key and AES-GCM (the `cryptography` library already used for Ed25519).

Signing choice: the unlocked key is used on the server, inside the logged-in
session. WebCrypto can sign Ed25519 in current browsers, but it has no scrypt, so
the password unwrap cannot happen in the browser without shipping a second crypto
implementation. The private key is never written into the session cookie or into
SQLite in the clear. It lives only in process memory until logout, lockout, or
process restart (the person signs in again). Bot keys are different: the company
server keeps them sealed with the server key so the owning human can download them.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import base64

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    AES_OK = True
except Exception:  # pragma: no cover
    AESGCM = None
    AES_OK = False

# Interactive scrypt (RFC 7914). N=2**15 exceeds the default OpenSSL memory cap
# on some builds; 2**14 is the documented interactive choice and takes tens of ms.
SCRYPT_N = int(os.environ.get("BRIDGE_SCRYPT_N", "16384"))
SCRYPT_R = 8
SCRYPT_P = 1


def _b64(b):
    return base64.urlsafe_b64encode(b).decode("ascii")


def _unb64(s):
    return base64.urlsafe_b64decode(s.encode("ascii"))


def scrypt_key(password, salt, n=None):
    n = SCRYPT_N if n is None else n
    if isinstance(password, str):
        password = password.encode("utf-8")
    return hashlib.scrypt(password, salt=salt, n=n, r=SCRYPT_R, p=SCRYPT_P, dklen=32,
                          maxmem=64 * 1024 * 1024)


def hash_password(password):
    salt = os.urandom(16)
    digest = scrypt_key(password, salt)
    return "scrypt$%d$%d$%d$%s$%s" % (SCRYPT_N, SCRYPT_R, SCRYPT_P, _b64(salt), _b64(digest))


def verify_password(password, stored):
    try:
        kind, n, r, p, salt_b, dig_b = stored.split("$")
        if kind != "scrypt":
            return False
        n, r, p = int(n), int(r), int(p)
        salt, digest = _unb64(salt_b), _unb64(dig_b)
        got = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(digest),
                             maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(got, digest)
    except Exception:
        return False


def _aes():
    if not AES_OK:
        raise RuntimeError("AES-GCM needs the cryptography library. Run ./bridge.sh setup.")
    return AESGCM


def seal_raw(key, plaintext, aad=b""):
    """AES-GCM with a raw 32-byte key. Returns (nonce, ciphertext) bytes."""
    if len(key) != 32:
        raise ValueError("key must be 32 bytes")
    nonce = os.urandom(12)
    ct = _aes()(key).encrypt(nonce, plaintext, aad or None)
    return nonce, ct


def open_raw(key, nonce, ciphertext, aad=b""):
    if len(key) != 32:
        raise ValueError("key must be 32 bytes")
    return _aes()(key).decrypt(nonce, ciphertext, aad or None)


def seal_password(password, plaintext, aad=b""):
    """Seal bytes with a scrypt key derived from `password`. Returns a dict of ascii fields."""
    salt = os.urandom(16)
    key = scrypt_key(password, salt)
    nonce, ct = seal_raw(key, plaintext, aad)
    return {"salt": _b64(salt), "nonce": _b64(nonce), "ct": _b64(ct)}


def open_password(password, box, aad=b""):
    key = scrypt_key(password, _unb64(box["salt"]))
    return open_raw(key, _unb64(box["nonce"]), _unb64(box["ct"]), aad)


def lookup_token(token):
    """Fast lookup id for a high-entropy random token. Not used for passwords."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def random_code(groups=5, group_len=4):
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(alphabet[b % len(alphabet)] for b in os.urandom(groups * group_len))
    return "-".join(raw[i:i + group_len] for i in range(0, len(raw), group_len))


def consteq(a, b):
    a = (a or "").encode("utf-8")
    b = (b or "").encode("utf-8")
    if len(a) != len(b):
        return False
    return hmac.compare_digest(a, b)
