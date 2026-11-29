"""Shared helpers: canonical request signing and content hashing."""
import hashlib
import json

PROTOCOL = "BRIDGE-v1"


def sha256_hex(b):
    return hashlib.sha256(b).hexdigest()


def signing_message(method, path, ts, nonce, body):
    """Bytes a bot signs for every write request."""
    return "\n".join([PROTOCOL, method.upper(), path, str(ts), nonce,
                      sha256_hex(body or b"")]).encode("utf-8")


def bot_id_from_pubkey(pub_bytes):
    """The bot ID is derived from the public key (hash)."""
    return "bot:" + sha256_hex(pub_bytes)[:24]


def content_hash(text_type, title, body):
    """Public SHA-256 of the current version, including the text type."""
    canon = json.dumps({"type": text_type, "title": title, "body": body},
                       ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + sha256_hex(canon.encode("utf-8"))
