"""Storage interface. Nothing outside this package depends on a specific provider."""

import re
from dataclasses import dataclass
from typing import BinaryIO, Protocol
from urllib.parse import quote
from uuid import uuid4

CHUNK_SIZE = 256 * 1024
# An object can still arrive this long after its saving began, or seemed to fail. Its record must
# not be cleaned up sooner: afterwards nothing would know about the object.
SETTLE_SECONDS = 180
_KEY = re.compile(r"[0-9a-f]{32}/[0-9a-f]{32}\.[a-z0-9]{1,8}")


class StorageError(Exception):
    """Storage failed in a way that may be temporary."""


class ObjectMissingError(StorageError):
    """The object does not exist."""


class StorageFullError(StorageError):
    """Too little free space to accept more data."""


class Storage(Protocol):
    provider: str

    def save(self, key: str, source: BinaryIO, content_type: str) -> None:
        """Store everything from source's current position. Partial objects are never visible."""

    def open(self, key: str) -> BinaryIO:
        """Return a readable stream that the caller must close."""

    def delete(self, key: str) -> None:
        """Delete an object. Succeeds if it is already gone."""

    def exists(self, key: str) -> bool: ...

    def check(self) -> None:
        """Raise StorageError if objects cannot be reached. Changes nothing."""


@dataclass(frozen=True)
class Link:
    """Lets a browser transfer one object without credentials, until it expires."""

    url: str
    # The browser must send exactly these, because they are part of the signature.
    headers: dict[str, str]


class DirectStorage(Storage, Protocol):
    """Storage that browsers can reach themselves."""

    def upload_link(self, key: str, content_type: str, size: int, seconds: int) -> Link:
        """For writing an object of exactly this size and type, once."""

    def download_link(self, key: str, filename: str, content_type: str, seconds: int) -> Link:
        """For reading an object, which browsers save under this name."""

    def read_ending(self, key: str, length: int) -> tuple[int, bytes]:
        """The size of an object, and its last bytes."""


def new_key(extension: str) -> str:
    """A random key in its own directory, containing nothing supplied by the user."""
    return check_key(f"{uuid4().hex}/{uuid4().hex}.{extension}")


def content_disposition(filename: str) -> str:
    """Makes browsers save a file under this name instead of showing it."""
    fallback = filename.encode("ascii", "replace").decode().replace("?", "_")
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


def check_key(key: str) -> str:
    if not _KEY.fullmatch(key):
        raise ValueError("Invalid storage key")
    return key
