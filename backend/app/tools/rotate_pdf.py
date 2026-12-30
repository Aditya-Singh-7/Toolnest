"""Rotate all or selected PDF pages clockwise."""

from pathlib import Path
from typing import Literal

from app.tools.base import Tool, ToolError, ToolLimits, ToolParameters
from app.tools.pdf import PageRanges, is_signed, open_pdf, save_pdf, select_pages


class RotateParameters(ToolParameters):
    angle: Literal[90, 180, 270]
    # Leave out to rotate every page.
    pages: PageRanges | None = None


def rotate_pdf(
    source: Path, target: Path, parameters: RotateParameters, limits: ToolLimits
) -> None:
    with open_pdf(source, limits) as pdf:
        if is_signed(pdf):
            raise ToolError("signed_document")
        for index in select_pages(parameters.pages, len(pdf.pages)):
            # Relative: a page that is already rotated turns further.
            pdf.pages[index].rotate(parameters.angle, relative=True)
        save_pdf(pdf, target)


ROTATE_PDF = Tool(
    id="rotate-pdf",
    parameters=RotateParameters,
    input_types=frozenset({"pdf"}),
    output_type="pdf",
    output_suffix="-rotated",
    process=rotate_pdf,
)
