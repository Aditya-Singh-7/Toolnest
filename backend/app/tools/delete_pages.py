"""Make a new PDF without the selected pages.

Their content, form fields and bookmarks do not stay in the file. This is still no redaction: see
the exceptions in PDF_PLATFORM.md.
"""

from pathlib import Path

from app.tools.base import Tool, ToolError, ToolLimits, ToolParameters
from app.tools.pdf import PageRanges, open_pdf, save_pages, select_pages


class DeleteParameters(ToolParameters):
    pages: PageRanges


def delete_pages(
    source: Path, target: Path, parameters: DeleteParameters, limits: ToolLimits
) -> None:
    with open_pdf(source, limits) as pdf:
        page_count = len(pdf.pages)
        unwanted = set(select_pages(parameters.pages, page_count))
        remaining = [index for index in range(page_count) if index not in unwanted]
        if not remaining:
            raise ToolError("no_pages_left")
        save_pages(pdf, remaining, target)


DELETE_PAGES = Tool(
    id="delete-pdf-pages",
    parameters=DeleteParameters,
    input_types=frozenset({"pdf"}),
    output_type="pdf",
    output_suffix="-trimmed",
    process=delete_pages,
)
