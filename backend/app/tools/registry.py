from app.tools.base import Tool
from app.tools.compress_pdf import COMPRESS_PDF
from app.tools.rotate_pdf import ROTATE_PDF

TOOLS: dict[str, Tool] = {tool.id: tool for tool in (COMPRESS_PDF, ROTATE_PDF)}
