from app.tools.base import Tool
from app.tools.rotate_pdf import ROTATE_PDF

TOOLS: dict[str, Tool] = {tool.id: tool for tool in (ROTATE_PDF,)}
