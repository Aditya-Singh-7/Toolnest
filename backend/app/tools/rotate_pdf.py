"""Rotate all or selected PDF pages clockwise."""

import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from app.tools.base import Tool, ToolError, ToolLimits, ToolParameters

_RANGE = r"\s*[0-9]{1,6}(\s*-\s*[0-9]{1,6})?\s*"


class RotateParameters(ToolParameters):
    angle: Literal[90, 180, 270]
    # Same format as the website: "1-3, 5". Leave out to rotate every page.
    pages: Annotated[str, Field(max_length=500, pattern=rf"^{_RANGE}(,{_RANGE})*$")] | None = None


def select_pages(pages: str | None, page_count: int) -> list[int]:
    """Convert "1-3, 5" to sorted zero-based page indexes."""
    if pages is None:
        return list(range(page_count))
    selected: set[int] = set()
    for part in pages.split(","):
        first, _, last = part.partition("-")
        start, end = int(first), int(last or first)
        if not 1 <= start <= end <= page_count:
            raise ToolError("invalid_pages")
        selected.update(range(start - 1, end))
    return sorted(selected)


def ran_out_of_memory(warnings: list) -> bool:
    """Whether the PDF library dropped content because of the memory limit.

    It treats a failed allocation as damage to work around: it logs a warning, leaves the object
    out and carries on, so the output would look fine but lack part of the document.
    """
    return any(
        re.search(r"bad.alloc|memory error|insufficient memory", str(warning))
        for warning in warnings
    )


def rotate_pdf(
    source: Path, target: Path, parameters: RotateParameters, limits: ToolLimits
) -> None:
    import pikepdf

    try:
        # Recovery is off because a repaired file can silently lose pages.
        with pikepdf.open(source, attempt_recovery=False, suppress_warnings=True) as pdf:
            if pdf.is_encrypted:
                # Saving would silently remove the owner's restrictions.
                raise ToolError("password_protected")
            page_count = len(pdf.pages)
            if page_count == 0:
                raise ToolError("invalid_file")
            if page_count > limits.max_pdf_pages:
                raise ToolError("too_many_pages")
            for index in select_pages(parameters.pages, page_count):
                # Relative: a page that is already rotated turns further.
                pdf.pages[index].rotate(parameters.angle, relative=True)
            # Given a path, save() may want to create a temporary file, which the sandbox forbids.
            with target.open("wb") as output:
                pdf.save(output)
            if ran_out_of_memory(pdf.get_warnings()):
                raise ToolError("processing_failed")
    except pikepdf.PasswordError:
        raise ToolError("password_protected") from None
    except pikepdf.PdfError:
        raise ToolError("invalid_file") from None


ROTATE_PDF = Tool(
    id="rotate-pdf",
    parameters=RotateParameters,
    input_types=frozenset({"pdf"}),
    output_type="pdf",
    output_suffix="-rotated",
    process=rotate_pdf,
)
