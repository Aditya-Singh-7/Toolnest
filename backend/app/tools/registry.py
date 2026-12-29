from app.tools.base import Tool
from app.tools.compress_pdf import COMPRESS_PDF
from app.tools.delete_pages import DELETE_PAGES
from app.tools.extract_pages import EXTRACT_PAGES
from app.tools.rotate_pdf import ROTATE_PDF

TOOLS: dict[str, Tool] = {
    tool.id: tool for tool in (COMPRESS_PDF, DELETE_PAGES, EXTRACT_PAGES, ROTATE_PDF)
}
