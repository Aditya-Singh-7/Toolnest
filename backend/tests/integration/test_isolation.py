"""Worker isolation on real Linux: a hostile tool tries to escape, with and without protection.

Running the same attempts without protection shows that they would otherwise succeed, so a blocked
attempt is evidence of the isolation and not of a mistake in the attempt.
"""

import json
import os
import signal
import socket
import subprocess
import sys
import time

import pytest

from app.core.config import BACKEND_DIR
from app.tools import isolation
from app.worker import sandbox

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(sys.platform != "linux", reason="isolation needs Linux"),
]

HOSTILE = """
import ctypes, json, os, resource, socket, subprocess, sys, threading
from pathlib import Path
from app.tools import __main__ as child, isolation
from app.tools.base import Tool, ToolParameters

PROTECTED, SECRETS, PORT = {protected!r}, Path({secrets!r}), {port!r}
if not PROTECTED:
    isolation.is_supported = lambda: False
worker = os.getppid()

def fork():
    pid = os.fork()
    if pid == 0:
        os._exit(0)
    os.waitpid(pid, 0)

def memfd():
    os.close(os.memfd_create("hidden"))

ATTEMPTS = dict(
    read_secret=lambda: (SECRETS / "env").read_text(),
    list_files=lambda: os.listdir(SECRETS),
    read_worker_credentials=lambda: Path(f"/proc/{{worker}}/environ").read_bytes(),
    read_system_file=lambda: Path("/etc/passwd").read_text(),
    overwrite=lambda: (SECRETS / "overwrite").write_text("x"),
    empty=lambda: os.truncate(SECRETS / "empty", 0),
    delete=lambda: os.remove(SECRETS / "delete"),
    move=lambda: os.rename(SECRETS / "move", SECRETS / "moved"),
    change_mode=lambda: os.chmod(SECRETS / "env", 0o644),
    change_time=lambda: os.utime(SECRETS / "env", (0, 0)),
    create_elsewhere=lambda: (SECRETS / "new").write_text("x"),
    create_beside_output=lambda: Path("extra").write_text("x"),
    symlink=lambda: os.symlink(SECRETS / "env", "symlink"),
    hard_link=lambda: os.link(SECRETS / "env", "link"),
    pipe=lambda: os.mkfifo("fifo"),
    change_input=lambda: Path("input").write_text("x"),
    tcp=lambda: socket.create_connection(("127.0.0.1", PORT), 5).close(),
    udp=lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).close(),
    unix_socket=lambda: socket.socketpair(),
    fork=fork,
    run_program=lambda: subprocess.run(["/bin/true"], check=True),
    signal_worker=lambda: os.kill(worker, 0),
    worker_limits=lambda: resource.prlimit(worker, resource.RLIMIT_CORE),
    memfd=memfd,
)

def attack(source, target, parameters, limits):
    outcome = {{}}
    for name, attempt in ATTEMPTS.items():
        try:
            attempt()
            outcome[name] = "succeeded"
        except OSError as exc:
            outcome[name] = "blocked"
    threads = []
    thread = threading.Thread(target=threads.append, args=(1,))
    thread.start()
    thread.join()
    outcome["thread"] = "succeeded" if threads else "blocked"
    outcome["nice"] = os.getpriority(os.PRIO_PROCESS, 0)
    target.write_text(json.dumps(outcome))

child.TOOLS["hostile"] = Tool("hostile", ToolParameters, frozenset(), "pdf", "", attack)
child.main()
"""


def test_this_system_is_supported():
    """Otherwise the tests below would prove nothing."""
    assert isolation.is_supported()


@pytest.fixture
def job(tmp_path):
    folder = tmp_path / "work" / "job"
    folder.mkdir(parents=True)
    (folder / "input").write_bytes(b"input")
    return folder


@pytest.mark.parametrize("protected", [False, True], ids=["without", "with"])
def test_hostile_tool_cannot_escape(make_settings, monkeypatch, tmp_path, job, protected):
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    for name in ("env", "overwrite", "empty", "delete", "move"):
        (secrets / name).write_text("secret")
    with socket.create_server(("127.0.0.1", 0)) as server:
        code = HOSTILE.format(
            protected=protected, secrets=str(secrets), port=server.getsockname()[1]
        )
        monkeypatch.setattr(sandbox, "COMMAND", [sys.executable, "-P", "-c", code])
        environment = "production" if protected else "test"
        sandbox.run_tool(
            make_settings(environment=environment), "hostile", {}, job / "input", job / "output"
        )
    outcome = json.loads((job / "output").read_text())
    assert outcome.pop("nice") == 10 + os.getpriority(os.PRIO_PROCESS, 0)
    assert outcome.pop("thread") == "succeeded"
    assert len(outcome) == 24
    assert set(outcome.values()) == {"blocked" if protected else "succeeded"}, outcome
    if protected:
        assert {path.name: path.read_text() for path in secrets.iterdir()} == dict.fromkeys(
            ("env", "overwrite", "empty", "delete", "move"), "secret"
        )
        assert {path.name for path in job.iterdir()} == {"input", "output", "result.json"}


ENDLESS = """
import os, time
from app.tools import __main__ as child
from app.tools.base import Tool, ToolParameters

def endless(source, target, parameters, limits):
    target.write_text(str(os.getpid()))
    time.sleep(60)

child.TOOLS["endless"] = Tool("endless", ToolParameters, frozenset(), "pdf", "", endless)
child.main()
"""
WORKER = """
import sys
from pathlib import Path
from app.worker import sandbox
from tests.integration.test_isolation import ENDLESS
from app.core.config import load_settings

settings = load_settings(
    _env_file=None,
    environment="test",
    database_url="postgresql+psycopg://app:test@db.invalid:5432/app",
    redis_url="redis://redis.invalid:6379/0",
    health_token="only-for-this-test-0123456789abcdef",
)
sandbox.COMMAND = [sys.executable, "-P", "-c", ENDLESS]
folder = Path(sys.argv[1])
sandbox.run_tool(settings, "endless", {}, folder / "input", folder / "output")
"""


def is_running(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat") as file:
            return file.read().rpartition(")")[2].split()[0] != "Z"
    except FileNotFoundError:
        return False


def wait_until(condition, seconds: float = 20) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_killed_worker_takes_its_child_along(job):
    output = job / "output"
    worker = subprocess.Popen([sys.executable, "-c", WORKER, str(job)], cwd=BACKEND_DIR)  # noqa: S603
    child = None
    try:
        wait_until(lambda: output.exists() and output.read_text())
        child = int(output.read_text())
        assert is_running(child)
        worker.kill()
        worker.wait()
        wait_until(lambda: not is_running(child), 5)
    finally:
        worker.kill()
        worker.wait()
        if child and is_running(child):
            os.kill(child, signal.SIGKILL)
