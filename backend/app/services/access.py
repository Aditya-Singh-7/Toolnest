"""Capability tokens: whoever holds a file's token may use that file and its jobs."""

import hashlib
import hmac
import secrets


def new_token() -> tuple[str, str]:
    """Return a random 256-bit token for the client and the hash to store."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    # A plain hash is enough: the token is random and too long to guess, unlike a password.
    return hashlib.sha256(token.encode()).hexdigest()


def token_matches(token: str, expected_hash: str | None) -> bool:
    return expected_hash is not None and hmac.compare_digest(hash_token(token), expected_hash)
