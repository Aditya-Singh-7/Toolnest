"""Checks that apply to every upload. Tool-specific checks belong to the tool."""

import os
import re
import unicodedata
from dataclasses import dataclass
from typing import BinaryIO

from app.core.errors import AppError

MAX_SAFE_NAME = 150
ENDING_BYTES = 2048
_UNSAFE = re.compile(r'[<>:"/\\|?*]')
_WINDOWS_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)", re.I)


@dataclass(frozen=True)
class FileType:
    id: str
    extension: str
    mime_type: str
    accepted_mime_types: frozenset[str]
    signature: bytes
    # Must appear near the end of the file, so that most damaged files are refused at once.
    ending: bytes = b""


PDF = FileType(
    id="pdf",
    extension="pdf",
    mime_type="application/pdf",
    # Browsers send octet-stream when the operating system does not recognise the extension.
    accepted_mime_types=frozenset(
        {"application/pdf", "application/x-pdf", "application/octet-stream"}
    ),
    signature=b"%PDF-",
    # Where the PDF library starts reading. It looks at the last 1,054 bytes only.
    ending=b"startxref",
)

# Every type accepted for upload. Add one only when a tool needs it.
FILE_TYPES = {file_type.extension: file_type for file_type in (PDF,)}


def display_name(filename: str) -> str:
    """The user's own name for the file, without characters that are unsafe to store or show."""
    name = re.split(r"[/\\]", filename)[-1]
    # Categories starting with C are control, formatting, surrogate and unassigned characters.
    return "".join(c for c in name if unicodedata.category(c)[0] != "C").strip()[:255]


def safe_name(filename: str, extension: str, suffix: str = "") -> str:
    """A name that is safe to save on any operating system, with the extension we detected."""
    name = unicodedata.normalize("NFKC", display_name(filename))
    stem = _UNSAFE.sub("_", os.path.splitext(name)[0]).strip(" .")
    if not stem or _WINDOWS_RESERVED.fullmatch(stem.split(".")[0]):
        stem = f"file_{stem}".rstrip("_")
    ending = f"{suffix}.{extension}"
    return stem[: MAX_SAFE_NAME - len(ending)].rstrip(" .") + ending


def _unsupported(message: str) -> AppError:
    return AppError(415, "unsupported_file_type", message)


def identify(filename: str | None, content_type: str | None) -> FileType:
    """The type that the client says the file has: its extension and declared type must agree."""
    extension = os.path.splitext(display_name(filename or ""))[1].lower().lstrip(".")
    file_type = FILE_TYPES.get(extension)
    if file_type is None:
        supported = ", ".join(sorted(FILE_TYPES)).upper()
        raise _unsupported(f"This file type is not supported. Supported types: {supported}")

    # Sent by the client, so a mismatch is a reason to refuse but a match proves nothing.
    declared = (content_type or "application/octet-stream").split(";")[0].strip().lower()
    if declared not in file_type.accepted_mime_types:
        raise _unsupported("The declared content type does not match the file extension")
    return file_type


def check_size(size: int, max_bytes: int) -> None:
    if size == 0:
        raise AppError(422, "empty_file", "The file is empty")
    if size > max_bytes:
        raise AppError(413, "content_too_large", "The file is too large")


def check_ending(file_type: FileType, ending: bytes) -> None:
    if file_type.ending not in ending:
        raise AppError(422, "damaged_file", "The file is damaged or incomplete")


def validate_upload(
    filename: str | None, content_type: str | None, content: BinaryIO, max_bytes: int
) -> tuple[FileType, int]:
    """Check size, extension, declared type, signature and ending. Returns the type and size."""
    file_type = identify(filename, content_type)
    size = content.seek(0, os.SEEK_END)
    content.seek(0)
    check_size(size, max_bytes)
    if content.read(len(file_type.signature)) != file_type.signature:
        raise _unsupported("The file content does not match its extension")
    content.seek(max(0, size - ENDING_BYTES))
    check_ending(file_type, content.read(ENDING_BYTES))
    content.seek(0)
    return file_type, size
