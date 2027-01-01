"""Who may call the worker service: only Cloud Tasks and Cloud Scheduler.

Cloud Run itself refuses everyone without the invoker role, before a request reaches this process.
It checks the token's signature and audience, and then replaces the signature. What is left to check
here is who calls and what for, so that Cloud Tasks cannot clean up and Scheduler cannot run jobs.

This does not replace the invoker role. If the service were made public, a made-up token that claims
to have lost its signature could pass. "deploy.sh verify" checks that it is not public.
"""

import logging

import jwt
from fastapi import Request

from app.core.errors import AppError

logger = logging.getLogger(__name__)

KEYS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
REMOVED = "SIGNATURE_REMOVED_BY_GOOGLE"


class CallerCheck:
    def __init__(self, audience: str, *, behind_cloud_run: bool) -> None:
        self._audience = audience
        self._behind_cloud_run = behind_cloud_run
        self._keys = jwt.PyJWKClient(KEYS_URL, cache_keys=True, lifespan=3600, timeout=5)

    def __call__(self, request: Request, allowed: str | None) -> None:
        """Raise AppError unless the request comes from the allowed service account."""
        header = request.headers.get("x-serverless-authorization") or request.headers.get(
            "authorization", ""
        )
        scheme, _, token = header.partition(" ")
        try:
            if scheme.lower() != "bearer" or not allowed:
                raise jwt.InvalidTokenError("no token")
            claims = self._decode(token.strip())
            if claims.get("email") != allowed or claims.get("email_verified") is not True:
                raise jwt.InvalidTokenError("another caller")
        except jwt.PyJWTError as exc:
            logger.warning("Caller refused", extra={"fields": {"reason": type(exc).__name__}})
            raise AppError(401, "unauthorized", "Not allowed") from None

    def _decode(self, token: str) -> dict:
        options = {"require": ["exp", "iat", "aud", "iss"]}
        checks = {"audience": self._audience, "issuer": ISSUERS, "leeway": 30}
        if self._behind_cloud_run and token.rpartition(".")[2] == REMOVED:
            # Not base64 of a real signature, so the library gets an empty one.
            unsigned = token.rpartition(".")[0] + "."
            names = ("exp", "iat", "aud", "iss")
            options |= {"verify_signature": False} | {f"verify_{name}": True for name in names}
            return jwt.decode(unsigned, options=options, **checks)
        key = self._keys.get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["RS256"], options=options, **checks)
