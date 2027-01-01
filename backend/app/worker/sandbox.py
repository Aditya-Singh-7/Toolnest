"""Run a tool in a separate process.

Documents are untrusted and parsed by native code, so the work happens in a process that can be
killed and receives no credentials. On Linux it also has resource limits and is isolated from the
network, other processes and all files but its own: see app.tools.isolation.

Cloud Run lacks what that needs, so there the process runs in a Cloud Run sandbox: without network,
environment or credentials, with a read-only file system and only its own folder to write to.
"""

import contextlib
import json
import logging
import os
import select
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR, ConfigurationError, Settings
from app.tools.base import RESULT_NAME, ToolError, ToolLimits

logger = logging.getLogger(__name__)

# Everything the child needs from the parent's environment. Never add settings here.
_PASSED_VARIABLES = ("PATH", "SYSTEMROOT", "LANG", "LC_ALL")
COMMAND = [sys.executable, "-P", "-m", "app.tools"]
_MAX_RESULT_BYTES = 1000
# How often a running job asks whether its result is still wanted.
CANCEL_CHECK_SECONDS = 1.0


CLOUD_RUN_SANDBOX = "/usr/local/gcp/bin/sandbox"
REQUEST_NAME = "request.json"
# Set when a Cloud Run sandbox was stopped by force. Whether everything in it ended is not known, so
# this process must not take another visitor's file.
must_replace_process = threading.Event()

# Tries what a sandbox must prevent, and reports what was possible. Gets its own folder, and a file
# outside of it like those of another job.
_PROBE = """
import os, pathlib, socket, sys
found = []
for address in (("169.254.169.254", 80), ("1.1.1.1", 443)):
    try:
        socket.create_connection(address, 2).close()
        found.append("network")
    except OSError:
        pass
for folder in ("/", "/var", "/opt/toolnest/backend"):
    try:
        pathlib.Path(folder, "probe").write_text("x")
        found.append("write")
    except OSError:
        pass
if os.environ.keys() & {"DATABASE_URL", "HEALTH_TOKEN", "R2_SECRET_ACCESS_KEY", "K_SERVICE"}:
    found.append("environment")
if pathlib.Path(sys.argv[2]).exists():
    found.append("files of other jobs")
pathlib.Path(sys.argv[1], "probe").write_text(",".join(found) or "isolated")
"""


def _sandbox_command(directory: Path, *command: str) -> list[str]:
    # At its own path, which exists: in a read-only file system a sandbox cannot create one. The
    # rest of /tmp is hidden from it.
    mount = f"type=bind,source={directory},destination={directory}"
    variables = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(BACKEND_DIR)}
    variables |= {name: str(directory) for name in ("TMPDIR", "HOME")}
    options = [part for item in variables.items() for part in ("--env", "=".join(item))]
    start = [CLOUD_RUN_SANDBOX, "do", "--stdin=false", "--mount", mount]
    return [*start, *options, "--", sys.executable, *command]


def check_cloud_run_sandbox(settings: Settings) -> None:
    """Refuse to start unless a sandbox works and keeps in what it must."""
    settings.work_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (
        tempfile.TemporaryDirectory(dir=settings.work_dir) as name,
        tempfile.NamedTemporaryFile(dir=settings.work_dir) as other,
    ):
        try:
            subprocess.run(  # noqa: S603
                _sandbox_command(Path(name), "-P", "-c", _PROBE, name, other.name),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=30,
                check=True,
            )
            report = Path(name, "probe").read_text()
        except (OSError, subprocess.SubprocessError) as exc:
            # From Google's program and our own probe, so there is nothing of a visitor in it.
            reason = (getattr(exc, "stderr", None) or b"").decode(errors="replace")[-1000:]
            logger.error("No Cloud Run sandbox", extra={"fields": {"reason": reason}})
            raise ConfigurationError(
                f"PDF processing cannot be isolated: no Cloud Run sandbox ({type(exc).__name__})"
            ) from None
    if report != "isolated":
        raise ConfigurationError(f"PDF processing is not isolated: the sandbox allows {report}")


class Cancelled(Exception):
    """The result is no longer wanted, so the process was stopped."""


def is_plain_file(path: Path) -> bool:
    """False for links, pipes and anything else that could lead the worker to other data."""
    try:
        found = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(found.st_mode) and found.st_nlink == 1


def _has_ended(process: subprocess.Popen[bytes], seconds: float) -> bool:
    """Wait for the process, at most this long. Popen.wait notices the end up to 50 ms late."""
    seconds = max(0.0, seconds)
    try:
        descriptor = os.pidfd_open(process.pid)
    except (AttributeError, OSError):  # Not Linux, or not allowed.
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(seconds)
    else:
        try:
            select.select([descriptor], [], [], seconds)
        finally:
            os.close(descriptor)
    return process.poll() is not None


def run_tool(
    settings: Settings,
    tool: str,
    parameters: dict[str, Any],
    source: Path,
    target: Path,
    cancelled: Callable[[], bool] = lambda: False,
) -> None:
    """Process source into target. Raises ToolError if it cannot be done, or Cancelled."""
    directory = target.parent
    result = directory / RESULT_NAME
    # The process may only write to files that exist, so it cannot fill the disk with others.
    target.touch(mode=0o600)
    result.touch(mode=0o600)
    in_sandbox = settings.isolation == "cloud_run_sandbox"
    request = {
        "tool": tool,
        "parameters": parameters,
        "source": str(source),
        "target": str(target),
        "limits": asdict(ToolLimits(max_pdf_pages=settings.max_pdf_pages)),
        "memory_bytes": settings.job_memory_limit_mb * 1024 * 1024,
        "cpu_seconds": settings.job_timeout_seconds + 5,
        "output_bytes": settings.max_output_bytes,
        "parent": os.getpid(),
        "require_isolation": settings.is_production,
        "in_sandbox": in_sandbox,
        "seconds": settings.job_timeout_seconds + 5,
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
    message = json.dumps(request).encode()
    command = COMMAND
    if in_sandbox:
        (directory / REQUEST_NAME).write_bytes(message)
        message = b""
        command = _sandbox_command(directory, *COMMAND[1:], str(directory / REQUEST_NAME))
    deadline = time.monotonic() + settings.job_timeout_seconds
    with subprocess.Popen(  # noqa: S603
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=directory,
        env=environment,
        **group,
    ) as process:
        try:
            # Much smaller than what a pipe takes at once, so this cannot block.
            with contextlib.suppress(OSError), process.stdin as pipe:
                pipe.write(message)
            while not _has_ended(process, min(deadline - time.monotonic(), CANCEL_CHECK_SECONDS)):
                if time.monotonic() >= deadline:
                    raise ToolError("processing_timeout")
                if cancelled():
                    raise Cancelled
        except BaseException:
            # Leaving the block then waits until the process has ended.
            process.kill()
            if in_sandbox:
                must_replace_process.set()
            raise

    if not is_plain_file(target) or not is_plain_file(result):
        raise ToolError("processing_failed")
    try:
        with result.open("rb") as report:
            error = json.loads(report.read(_MAX_RESULT_BYTES))["error"]
    except (OSError, ValueError, KeyError, TypeError):
        # The child died before reporting: a crash, or a memory or file size limit.
        raise ToolError("processing_failed") from None
    if error:
        raise ToolError(str(error))
