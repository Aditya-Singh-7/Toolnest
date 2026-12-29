"""Make a new PDF of the selected pages, in their original order."""

from pathlib import Path

from app.tools.base import Tool, ToolLimits, ToolParameters
from app.tools.pdf import PageRanges, open_pdf, save_pages, select_pages


class ExtractParameters(ToolParameters):
    pages: PageRanges


def extract_pages(
    source: Path, target: Path, parameters: ExtractParameters, limits: ToolLimits
) -> None:
    with open_pdf(source, limits) as pdf:
        save_pages(pdf, select_pages(parameters.pages, len(pdf.pages)), target)


EXTRACT_PAGES = Tool(
    id="extract-pdf-pages",
    parameters=ExtractParameters,
    input_types=frozenset({"pdf"}),
    output_type="pdf",
    output_suffix="-extracted",
    process=extract_pages,
)
