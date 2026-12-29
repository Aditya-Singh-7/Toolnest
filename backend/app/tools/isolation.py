"""Lock the current process down before it opens an untrusted file (Linux on x86-64).

Landlock limits which files it can reach, and a seccomp filter blocks the network, new programs
and contact with other processes. Both are built into Linux, need no privileges, and cannot be
undone by the process. See "Worker isolation" in the README.
"""

import ctypes
import os
import platform
import struct
import sys
from pathlib import Path

# Version 3 (Linux 6.2) is the first that stops a process from emptying files it cannot write.
MIN_LANDLOCK = 3

_APP_DIR = Path(__file__).resolve().parents[1]
_LIBRARIES = ("/lib", "/lib64", "/usr/lib", "/usr/lib64", "/usr/local/lib")
_SYSTEM_FILES = ("/etc/ld.so.cache", "/dev/null", "/dev/urandom")

# Landlock (linux/landlock.h)
_CREATE_RULESET, _ADD_RULE, _RESTRICT_SELF = 444, 445, 446
_WRITE_FILE, _READ_FILE, _READ_DIR, _TRUNCATE = 1 << 1, 1 << 2, 1 << 3, 1 << 14

# prctl (linux/prctl.h)
_SET_PARENT_DEATH_SIGNAL, _SET_SECCOMP, _SET_NO_NEW_PRIVILEGES = 1, 22, 38

# x86-64 system call numbers. Refused whatever their arguments:
_REFUSED = (
    *(29, 30, 31, 64, 65, 66, 68, 69, 70, 71, 220, 240, 241),  # shared memory, message queues
    *(41, 42, 43, 49, 50, 53, 288),  # socket, connect, accept, bind, listen, socketpair, accept4
    *(57, 58, 59, 322),  # fork, vfork, execve, execveat
    *(62, 129, 200, 297, 424),  # signals: kill, rt_sigqueueinfo, tkill, rt_tgsigqueueinfo, pidfd
    *(101, 310, 311, 312, 434, 438, 440, 448),  # ptrace and other access to processes
    *(90, 91, 268),  # chmod: Landlock does not cover the owner, mode, attributes and times of files
    *(92, 93, 94, 260),  # chown
    *(188, 189, 190, 197, 198, 199),  # extended attributes
    *(132, 235, 261, 280),  # file times
    *(141, 142, 144, 203, 251, 256, 279, 314),  # priorities and placement of processes
    *(165, 166, 272, 308, 428, 429, 430, 431, 432, 433, 442),  # mounts and namespaces
    *(248, 249, 250),  # kernel keyrings, shared by processes of one user
    *(298, 303, 304, 321, 323, 425, 426, 427),  # perf, file handles, bpf, userfaultfd, io_uring
    *(319, 447),  # memfd: memory that the address space limit does not count once unmapped
)
_FCNTL, _CLONE, _PRCTL, _TGKILL, _PRLIMIT, _CLONE3 = 72, 56, 157, 234, 302, 435
# Later system calls did not exist when this list was written.
_FIRST_UNKNOWN = 452
_CLONE_THREAD = 0x10000
_SET_OWNER, _SET_SIGNAL, _SET_OWNER_EX = 8, 10, 15

_EPERM, _ENOSYS = 1, 38


class IsolationError(RuntimeError):
    """The process could not be locked down, so it must not open the file."""


def _libc() -> ctypes.CDLL:
    return ctypes.CDLL(None, use_errno=True)


def _call(name: str, function, *arguments) -> int:
    result = function(*arguments)
    if result < 0:
        raise IsolationError(f"{name} failed: {os.strerror(ctypes.get_errno())}")
    return result


def _syscall(name: str, number: int, *arguments) -> int:
    function = _libc().syscall
    function.restype = ctypes.c_long
    return _call(name, function, ctypes.c_long(number), *arguments)


def _prctl(name: str, option: int, *arguments) -> int:
    values = [ctypes.c_ulong(a) if isinstance(a, int) else a for a in arguments]
    values += [ctypes.c_ulong(0)] * (4 - len(values))
    return _call(name, _libc().prctl, ctypes.c_int(option), *values)


def _landlock_version() -> int:
    return _syscall("landlock", _CREATE_RULESET, None, ctypes.c_size_t(0), ctypes.c_uint32(1))


def is_supported() -> bool:
    """Whether this system can isolate a process."""
    if sys.platform != "linux" or platform.machine() != "x86_64" or sys.maxsize < 2**32:
        return False
    try:
        return _landlock_version() >= MIN_LANDLOCK
    except IsolationError:
        return False


def die_with_parent(parent: int) -> None:
    """End this process when the worker ends, even if the worker is killed."""
    if sys.platform != "linux":
        return
    _prctl("parent death signal", _SET_PARENT_DEATH_SIGNAL, 9)
    if os.getppid() != parent:
        # It ended before the request above.
        raise SystemExit(1)


def _program_directories() -> list[Path]:
    """Where Python and the installed packages are. Never backend/ itself, which holds .env."""
    found = [Path(entry).resolve() for entry in sys.path if entry]
    found = [path for path in found if path.is_dir() and not _APP_DIR.is_relative_to(path)]
    return [_APP_DIR, *found, *map(Path, _LIBRARIES)]


def _restrict_files(readable: list[Path], writable: list[Path]) -> None:
    version = _landlock_version()
    everything = (1 << (16 if version >= 5 else 15)) - 1
    # Files, then network ports, then sockets and signals of processes outside. Older versions
    # know fewer of these, and the seccomp filter covers the last two in any case.
    fields = (everything, 0b11, 0b11)[: 3 if version >= 6 else 2 if version >= 4 else 1]
    attributes = struct.pack(f"={len(fields)}Q", *fields)
    rules = _syscall(
        "landlock_create_ruleset",
        _CREATE_RULESET,
        attributes,
        ctypes.c_size_t(len(attributes)),
        ctypes.c_uint32(0),
    )
    try:
        allowed = [(path, _READ_FILE) for path in (*readable, *map(Path, _SYSTEM_FILES))]
        allowed += [(path, _READ_FILE | _WRITE_FILE | _TRUNCATE) for path in writable]
        allowed += [(path, _READ_FILE | _READ_DIR) for path in _program_directories()]
        for path, access in allowed:
            try:
                handle = os.open(path, os.O_PATH | os.O_CLOEXEC)
            except FileNotFoundError:
                continue
            try:
                _syscall(
                    "landlock_add_rule",
                    _ADD_RULE,
                    ctypes.c_int(rules),
                    ctypes.c_int(1),
                    struct.pack("=Qi", access, handle),
                    ctypes.c_uint32(0),
                )
            finally:
                os.close(handle)
        _syscall("landlock_restrict_self", _RESTRICT_SELF, ctypes.c_int(rules), ctypes.c_uint32(0))
    finally:
        os.close(rules)


def build_filter(pid: int) -> list[tuple[int, int, int, int]]:
    """The seccomp program, as (code, jump if true, jump if false, value)."""
    load, equal, at_least, any_bit, give = 0x20, 0x15, 0x35, 0x45, 0x06
    allow, kill = 0x7FFF0000, 0x80000000

    def refuse(error: int) -> tuple[int, int, int, int]:
        return give, 0, 0, 0x00050000 | error

    def argument(index: int) -> tuple[int, int, int, int]:
        return load, 0, 0, 16 + 8 * index

    program = [
        (load, 0, 0, 4),
        # Another architecture has other numbers: never let one through.
        (equal, 1, 0, 0xC000003E),
        (give, 0, 0, kill),
        (load, 0, 0, 0),
        # "Does not exist" makes the C library fall back to older calls.
        (at_least, 0, 1, _FIRST_UNKNOWN),
        refuse(_ENOSYS),
        (equal, 0, 1, _CLONE3),
        refuse(_ENOSYS),
    ]
    for number in _REFUSED:
        program += [(equal, 0, 1, number), refuse(_EPERM)]
    # Threads but not processes; signals and limits for itself only; the link to the worker's life
    # stays; no signals sent through file descriptors.
    checks = [
        (_CLONE, 0, [(any_bit, 1, 0, _CLONE_THREAD), refuse(_EPERM)]),
        (_TGKILL, 0, [(equal, 1, 0, pid), refuse(_EPERM)]),
        (_PRLIMIT, 0, [(equal, 2, 0, 0), (equal, 1, 0, pid), refuse(_EPERM)]),
        (_PRCTL, 0, [(equal, 0, 1, _SET_PARENT_DEATH_SIGNAL), refuse(_EPERM)]),
        (
            _FCNTL,
            1,
            [
                (equal, 2, 0, _SET_OWNER),
                (equal, 1, 0, _SET_SIGNAL),
                (equal, 0, 1, _SET_OWNER_EX),
                refuse(_EPERM),
            ],
        ),
    ]
    for number, index, steps in checks:
        block = [argument(index), *steps, (give, 0, 0, allow)]
        program += [(equal, 0, len(block), number), *block]
    return [*program, (give, 0, 0, allow)]


def _restrict_system_calls() -> None:
    program = build_filter(os.getpid())
    code = ctypes.create_string_buffer(b"".join(struct.pack("=HBBI", *step) for step in program))
    header = struct.pack("@HP", len(program), ctypes.addressof(code))
    _prctl("seccomp", _SET_SECCOMP, 2, header)


def isolate(readable: list[Path], writable: list[Path]) -> None:
    """Allow only the given existing files, the program itself, and nothing else. Permanent."""
    _prctl("no_new_privs", _SET_NO_NEW_PRIVILEGES, 1)
    _restrict_files(readable, writable)
    _restrict_system_calls()
