"""Structured JSON logging with request IDs and redaction of secrets."""

import json
import logging
import re
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from app.core.config import Settings

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

_APP_DIR = Path(__file__).resolve().parents[1]

REDACTED = "[REDACTED]"
_URL_CREDENTIALS = re.compile(r"(?<=://)[^/\s@]*:[^/\s]*(?=@)")
_SENSITIVE_KEY = re.compile(r"password|passwd|secret|token|authorization|cookie|api_?key", re.I)


def _is_application_code(filename: str) -> bool:
    path = Path(filename)
    return path.is_relative_to(_APP_DIR) and not path.is_relative_to(_APP_DIR / "middleware")


def describe_exception(exc: BaseException) -> dict[str, str]:
    """Identify an exception without its message, which could contain user data or secrets."""
    details = {"exception_type": f"{type(exc).__module__}.{type(exc).__qualname__}"}
    frames = traceback.extract_tb(exc.__traceback__)
    if frames:
        # Prefer our own code over library internals, but skip the middleware every request
        # passes through: it would hide where the failure really happened.
        own = [frame for frame in frames if _is_application_code(frame.filename)]
        frame = (own or frames)[-1]
        details["exception_location"] = (
            f"{Path(frame.filename).name}:{frame.lineno} in {frame.name}"
        )
    return details


class JsonFormatter(logging.Formatter):
    """One JSON object per line. Pass structured data with ``extra={"fields": {...}}``."""

    def __init__(self, *, secrets: list[str], include_tracebacks: bool) -> None:
        super().__init__()
        # Longest first, so a secret containing another one is fully replaced.
        self._secrets = sorted({s for s in secrets if s}, key=len, reverse=True)
        self._include_tracebacks = include_tracebacks

    def _redact(self, value: object) -> object:
        if isinstance(value, dict):
            return {
                str(k): REDACTED if _SENSITIVE_KEY.search(str(k)) else self._redact(v)
                for k, v in value.items()
            }
        if isinstance(value, list | tuple):
            return [self._redact(item) for item in value]
        if value is None or isinstance(value, bool | int | float):
            return value
        text = str(value)
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        return _URL_CREDENTIALS.sub(REDACTED, text)

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id := request_id_var.get():
            entry["request_id"] = request_id
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            entry.update({k: v for k, v in fields.items() if k not in entry})
        if record.exc_info and record.exc_info[1]:
            entry.update(describe_exception(record.exc_info[1]))
            if self._include_tracebacks:
                entry["traceback"] = self.formatException(record.exc_info)
        return json.dumps(self._redact(entry), ensure_ascii=True)


def _secret_values(settings: Settings) -> list[str]:
    values = [settings.health_token.get_secret_value()]
    for key in (settings.r2_access_key_id, settings.r2_secret_access_key):
        if key:
            values.append(key.get_secret_value())
    for url in filter(None, (settings.database_url, settings.redis_url)):
        raw = url.get_secret_value()
        values.append(raw)
        if password := urlsplit(raw).password:
            values += [password, unquote(password)]
    # Replacing very short strings would garble unrelated text; URL redaction covers those.
    return [value for value in values if len(value) >= 6]


def configure_logging(settings: Settings) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        JsonFormatter(
            secrets=_secret_values(settings), include_tracebacks=not settings.is_production
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.log_level)

    # Send uvicorn's own messages through the same formatter.
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # At DEBUG these libraries log signed requests and message contents.
    for name in ("boto3", "botocore", "s3transfer", "urllib3", "dramatiq", "jwt"):
        logging.getLogger(name).setLevel(max(logging.INFO, root.level))
    # Replaced by our access log, which leaves out query strings and client addresses.
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False
