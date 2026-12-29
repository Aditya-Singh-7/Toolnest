"""The child side of app.worker.sandbox: ``python -m app.tools`` with a request on stdin.

Imports only the tools, never settings or the database.
"""

import json
import sys
from pathlib import Path
from typing import Any

from app.tools.base import RESULT_NAME, ToolError, ToolLimits
from app.tools.registry import TOOLS


def _apply_limits(request: dict[str, Any]) -> None:
    if sys.platform == "win32":
        return
    import resource

    for limit, value in (
        (resource.RLIMIT_AS, request["memory_bytes"]),
        (resource.RLIMIT_CPU, request["cpu_seconds"]),
        (resource.RLIMIT_FSIZE, request["output_bytes"]),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(limit, (value, value))


def main() -> None:
    request = json.load(sys.stdin)
    _apply_limits(request)
    tool = TOOLS[request["tool"]]
    target = Path(request["target"])
    error = None
    try:
        tool.process(
            Path(request["source"]),
            target,
            tool.parameters.model_validate(request["parameters"]),
            ToolLimits(**request["limits"]),
        )
    except ToolError as exc:
        error = exc.code
    except Exception:
        error = "processing_failed"
    (target.parent / RESULT_NAME).write_text(json.dumps({"error": error}), encoding="utf-8")


if __name__ == "__main__":
    main()
