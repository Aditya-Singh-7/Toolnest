"""Run a tool in a separate process.

Documents are untrusted and parsed by native code, so the work happens in a process that can be
killed, has resource limits (on Linux) and receives no credentials.
"""

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR, Settings
from app.tools.base import RESULT_NAME, ToolError, ToolLimits

# Everything the child needs from the parent's environment. Never add settings here.
_PASSED_VARIABLES = ("PATH", "SYSTEMROOT", "LANG", "LC_ALL")


def run_tool(
    settings: Settings, tool: str, parameters: dict[str, Any], source: Path, target: Path
) -> None:
    """Process source into target. Raises ToolError if it cannot be done."""
    directory = target.parent
    request = {
        "tool": tool,
        "parameters": parameters,
        "source": str(source),
        "target": str(target),
        "limits": asdict(ToolLimits(max_pdf_pages=settings.max_pdf_pages)),
        "memory_bytes": settings.job_memory_limit_mb * 1024 * 1024,
        "cpu_seconds": settings.job_timeout_seconds + 5,
        "output_bytes": settings.max_output_bytes,
    }
    environment = {name: os.environ[name] for name in _PASSED_VARIABLES if name in os.environ}
    environment |= {name: str(directory) for name in ("TMPDIR", "TEMP", "TMP", "HOME")}
    environment["PYTHONPATH"] = str(BACKEND_DIR)
    # In its own group, so Ctrl+C in a terminal lets the current job finish.
    group: dict[str, Any] = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    try:
        subprocess.run(
            [sys.executable, "-P", "-m", "app.tools"],
            input=json.dumps(request).encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=directory,
            env=environment,
            timeout=settings.job_timeout_seconds,
            check=False,
            **group,
        )
    except subprocess.TimeoutExpired:
        raise ToolError("processing_timeout") from None

    try:
        error = json.loads((directory / RESULT_NAME).read_text(encoding="utf-8"))["error"]
    except (OSError, ValueError, KeyError):
        # The child died before reporting: a crash, or a memory or file size limit.
        raise ToolError("processing_failed") from None
    if error:
        raise ToolError(error)
