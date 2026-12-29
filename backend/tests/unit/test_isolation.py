"""The parts of worker isolation that can be tested on any system.

tests/integration/test_isolation.py shows that Linux really enforces them.
"""

import os
import sys

import pytest

from app.core.config import ConfigurationError
from app.tools import isolation
from app.tools.base import ToolError
from app.worker import sandbox
from app.worker.__main__ import check_isolation
from tests.support import make_pdf, read_pages

ALLOW, KILL, EPERM, ENOSYS = 0x7FFF0000, 0x80000000, 0x00050001, 0x00050026
X86_64 = 0xC000003E
PID = 4321


def decide(number: int, *arguments: int, arch: int = X86_64) -> int:
    """Run the filter the way Linux does."""
    program = isolation.build_filter(PID)
    data = {0: number, 4: arch} | {16 + 8 * i: value for i, value in enumerate(arguments)}
    position = value = 0
    while True:
        code, if_true, if_false, k = program[position]
        position += 1
        if code == 0x20:
            value = data.get(k, 0)
        elif code == 0x06:
            return k
        else:
            matches = {0x15: value == k, 0x35: value >= k, 0x45: bool(value & k)}[code]
            position += if_true if matches else if_false


@pytest.mark.parametrize("number", [0, 1, 3, 9, 257, 334, 451], ids="call-{}".format)
def test_ordinary_calls_are_allowed(number):
    assert decide(number) == ALLOW


@pytest.mark.parametrize("number", isolation._REFUSED, ids="call-{}".format)
def test_dangerous_calls_are_refused(number):
    assert decide(number) == EPERM


def test_calls_that_depend_on_their_arguments():
    assert decide(56, 0x3D0F00) == ALLOW, "a thread"
    assert decide(56, 17) == EPERM, "a process"
    assert decide(234, PID) == ALLOW and decide(234, PID + 1) == EPERM
    assert decide(302, 0) == decide(302, PID) == ALLOW and decide(302, PID + 1) == EPERM
    assert decide(157, 15) == ALLOW and decide(157, 1) == EPERM
    assert decide(72, 3, 1) == decide(72, 3, 3) == ALLOW
    assert [decide(72, 3, command) for command in (8, 10, 15)] == [EPERM] * 3


def test_unknown_calls_and_architectures():
    # clone3 must look missing, or the C library would not fall back to clone.
    assert decide(435) == decide(452) == decide(500) == decide(0x40000000) == ENOSYS
    assert decide(0, arch=0x40000003) == KILL


def test_backend_folder_itself_is_not_readable():
    """It holds .env."""
    directories = isolation._program_directories()
    assert isolation._APP_DIR in directories
    assert not any(isolation._APP_DIR.parent.is_relative_to(path) for path in directories)


def test_worker_refuses_to_start_unprotected_in_production(make_settings, monkeypatch):
    monkeypatch.setattr(isolation, "is_supported", lambda: False)
    check_isolation(make_settings())
    with pytest.raises(ConfigurationError, match="cannot be isolated"):
        check_isolation(make_settings(environment="production"))


@pytest.fixture
def run(make_settings, tmp_path, monkeypatch):
    """Run a job directory's worth of work, optionally with other code in the child."""

    def factory(code: str | None = None, **overrides: object):
        folder = tmp_path / "job"
        folder.mkdir()
        source, target = folder / "input", folder / "output"
        source.write_bytes(make_pdf())
        if code:
            monkeypatch.setattr(sandbox, "COMMAND", [sys.executable, "-P", "-c", code])
        settings = make_settings(**overrides)
        sandbox.run_tool(settings, "rotate-pdf", {"angle": 90}, source, target)
        return target

    return factory


UNSUPPORTED = """
from app.tools import __main__ as child, isolation
isolation.is_supported = lambda: False
child.main()
"""


def test_child_refuses_to_run_unprotected_in_production(run):
    with pytest.raises(ToolError, match="processing_failed"):
        run(UNSUPPORTED, environment="production")


def test_child_runs_unprotected_in_development(run):
    assert read_pages(run(UNSUPPORTED).read_bytes()) == [(100, 90)]


@pytest.mark.parametrize("name", ["output", "result.json"])
@pytest.mark.parametrize("kind", ["link", "symlink"])
def test_disguised_links_are_refused(run, tmp_path, name, kind):
    """A child that got past the isolation must not trick the worker into reading another file."""
    if kind == "symlink" and sys.platform == "win32":
        pytest.skip("Windows needs a privilege to create symbolic links")
    other = tmp_path / "other"
    other.write_bytes(b'{"error": null}')
    code = f"""
import os
from app.tools import __main__ as child, isolation
isolation.is_supported = lambda: False
child.main()
os.remove({name!r})
os.{kind}({str(other)!r}, {name!r})
"""
    with pytest.raises(ToolError, match="processing_failed"):
        run(code)


def test_missing_output_is_refused(tmp_path):
    assert not sandbox.is_plain_file(tmp_path / "missing")
    assert not sandbox.is_plain_file(tmp_path)
    (tmp_path / "file").touch()
    assert sandbox.is_plain_file(tmp_path / "file")
    os.link(tmp_path / "file", tmp_path / "second")
    assert not sandbox.is_plain_file(tmp_path / "file")
