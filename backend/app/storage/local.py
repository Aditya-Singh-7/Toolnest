"""Files on the local disk, for development or a single server."""

import os
import shutil
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from app.storage.base import (
    CHUNK_SIZE,
    ObjectMissingError,
    StorageError,
    StorageFullError,
    check_key,
)


class LocalStorage:
    provider = "local"

    def __init__(self, root: Path, min_free_bytes: int = 0) -> None:
        self._root = root
        self._min_free_bytes = min_free_bytes

    def _path(self, key: str) -> Path:
        # check_key allows only hexadecimal names, so the path cannot leave the root.
        return self._root / check_key(key)

    def _prepare(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if shutil.disk_usage(self._root).free < self._min_free_bytes:
            raise StorageFullError("Not enough free disk space")

    def save(self, key: str, source: BinaryIO, content_type: str) -> None:
        path = self._path(key)
        temporary = path.with_name(f"{uuid4().hex}.part")
        try:
            self._prepare()
            path.parent.mkdir(exist_ok=True, mode=0o700)
            try:
                descriptor = os.open(
                    temporary,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                    0o600,
                )
                with os.fdopen(descriptor, "wb") as target:
                    shutil.copyfileobj(source, target, CHUNK_SIZE)
                os.replace(temporary, path)
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
        except OSError as exc:
            raise StorageError("Could not save the object") from exc

    def open(self, key: str) -> BinaryIO:
        try:
            return self._path(key).open("rb")
        except FileNotFoundError as exc:
            raise ObjectMissingError("Object not found") from exc
        except OSError as exc:
            raise StorageError("Could not open the object") from exc

    def delete(self, key: str) -> None:
        directory = self._path(key).parent
        try:
            # The directory holds this object and, after a crash, perhaps a partial copy.
            if directory.is_dir():
                for item in directory.iterdir():
                    item.unlink(missing_ok=True)
                directory.rmdir()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise StorageError("Could not delete the object") from exc

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def check(self) -> None:
        try:
            self._prepare()
        except OSError as exc:
            raise StorageError("Could not use the storage directory") from exc
