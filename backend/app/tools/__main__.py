"""The child side of app.worker.sandbox: ``python -m app.tools`` with a request on stdin.

Imports only the tools, never settings or the database.
"""

import errno
import json
import os
import sys
from pathlib import Path
from typing import Any

from app.tools import isolation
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
        (resource.RLIMIT_NOFILE, 64),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(limit, (value, value))
    # The API, PostgreSQL and Redis come first.
    os.nice(10)


def main() -> None:
    request = json.load(sys.stdin)
    isolation.die_with_parent(request["parent"])
    _apply_limits(request)
    tool = TOOLS[request["tool"]]
    source, target = Path(request["source"]), Path(request["target"])
    result = target.parent / RESULT_NAME
    # An error here ends the process before it has opened the file.
    if isolation.is_supported():
        isolation.isolate([source], [target, result])
    elif request["require_isolation"]:
        raise isolation.IsolationError("this system cannot isolate the process")
    error = None
    try:
        tool.process(
            source,
            target,
            tool.parameters.model_validate(request["parameters"]),
            ToolLimits(**request["limits"]),
        )
    except ToolError as exc:
        error = exc.code
    except OSError as exc:
        # The system refuses to write more than RLIMIT_FSIZE allows.
        error = "output_too_large" if exc.errno == errno.EFBIG else "processing_failed"
    except Exception:
        error = "processing_failed"
    result.write_text(json.dumps({"error": error}), encoding="utf-8")


if __name__ == "__main__":
    main()
