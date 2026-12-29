import io

import pytest

from app.core.errors import AppError
from app.files.validation import MAX_SAFE_NAME, display_name, safe_name, validate_upload

PDF = b"%PDF-1.7 content startxref 0"


@pytest.mark.parametrize(
    ("filename", "mime", "content", "status", "code"),
    [
        ("a.exe", "application/pdf", PDF, 415, "unsupported_file_type"),
        ("a.pdf.exe", "application/pdf", PDF, 415, "unsupported_file_type"),
        ("a.pdf\x00.exe", "application/pdf", PDF, 415, "unsupported_file_type"),
        ("pdf", "application/pdf", PDF, 415, "unsupported_file_type"),
        ("", "application/pdf", PDF, 415, "unsupported_file_type"),
        (None, "application/pdf", PDF, 415, "unsupported_file_type"),
        ("a.pdf", "text/html", PDF, 415, "unsupported_file_type"),
        ("a.pdf", "application/pdf", b"MZ\x90 program", 415, "unsupported_file_type"),
        ("a.pdf", "application/pdf", b"junk" + PDF, 415, "unsupported_file_type"),
        ("a.pdf", "application/pdf", b"%PD", 415, "unsupported_file_type"),
        ("a.pdf", "application/pdf", b"", 422, "empty_file"),
        ("a.pdf", "application/pdf", b"%PDF-", 422, "damaged_file"),
        ("a.pdf", "application/pdf", b"%PDF-1.7 content", 422, "damaged_file"),
        ("a.pdf", "application/pdf", PDF[:-5], 422, "damaged_file"),
        ("a.pdf", "application/pdf", PDF + b"x" * 100, 413, "content_too_large"),
    ],
)
def test_rejected_uploads(filename, mime, content, status, code):
    with pytest.raises(AppError) as error:
        validate_upload(filename, mime, io.BytesIO(content), max_bytes=50)
    assert (error.value.status_code, error.value.code) == (status, code)


@pytest.mark.parametrize(
    "mime", ["application/pdf", "Application/PDF; x=1", "application/octet-stream", "", None]
)
def test_accepted_uploads(mime):
    content = io.BytesIO(PDF)
    file_type, size = validate_upload("A.PDF", mime, content, max_bytes=len(PDF))
    assert (file_type.id, size, content.tell()) == ("pdf", len(PDF), 0)


def test_ending_is_looked_for_only_near_the_end():
    validate_upload("a.pdf", None, io.BytesIO(PDF + b"\n" * 1000), max_bytes=10_000)
    with pytest.raises(AppError, match="damaged"):
        validate_upload("a.pdf", None, io.BytesIO(PDF + b"\n" * 3000), max_bytes=10_000)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Users\\me\\report.pdf", "report.pdf"),
        ('a<b>:"|?*.pdf', "a_b______.pdf"),
        ("..pdf", "pdf.pdf"),
        ("", "file.pdf"),
        ("CON.pdf", "file_CON.pdf"),
        ("nul.tar.pdf", "file_nul.tar.pdf"),
        ("a\r\nb\u202ec.pdf", "abc.pdf"),
        ("हिंदी.pdf", "हिंदी.pdf"),
    ],
)
def test_safe_name(filename, expected):
    assert safe_name(filename, "pdf") == expected


def test_long_names_are_shortened():
    name = safe_name("x" * 1000 + ".pdf", "pdf", "-rotated")
    assert len(name) == MAX_SAFE_NAME and name.endswith("x-rotated.pdf")
    assert len(display_name("x" * 1000)) == 255
