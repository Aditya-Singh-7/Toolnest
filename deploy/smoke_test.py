"""Tests of the running containers. Needs only Python and Docker; run it from deploy/.

    python smoke_test.py --ca root.crt ready site pipeline containers network database

Each word is one group of checks. It uses the Compose files that COMPOSE_FILE names. "recovery"
stops services and "limits" uses up a rate limit, so do not run those while others use the server.
"""

import argparse
import http.client
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

APP_SERVICES = ("api", "worker", "cleanup")
SERVICES = ("caddy", *APP_SERVICES, "postgres", "redis")
UPLOAD, JOBS = "/api/v1/files/upload", "/api/v1/jobs"
failures: list[str] = []


def check(name: str, passed: object, detail: object = "") -> None:
    print(f"{'ok   ' if passed else 'FAIL '} {name}" + (f": {detail}" if detail and not passed else ""), flush=True)
    if not passed:
        failures.append(name)


def docker(*command: str, stdin: bytes | None = None, ok: bool = True) -> str:
    done = subprocess.run(["docker", *command], input=stdin, capture_output=True, timeout=300)
    if ok and done.returncode:
        raise RuntimeError(f"docker {' '.join(command)[:200]} failed:\n{done.stderr.decode()[-2000:]}")
    return done.stdout.decode()


def inside(service: str, *command: str, stdin: bytes | None = None, ok: bool = True) -> str:
    return docker("compose", "exec", "-T", service, *command, stdin=stdin, ok=ok)


def python_inside(service: str, code: str, ok: bool = True) -> str:
    return inside(service, "python", "-c", code, ok=ok).strip()


def container(service: str) -> dict:
    name = docker("compose", "ps", "--all", "--quiet", service).split()
    if len(name) != 1:
        raise RuntimeError(f"expected one container for {service}, found {len(name)}")
    return json.loads(docker("inspect", name[0]))[0]


def wait_for(done, seconds: float, pause: float = 1) -> bool:
    deadline = time.monotonic() + seconds
    while not (result := done()):
        if time.monotonic() > deadline:
            return False
        time.sleep(pause)
    return bool(result)


class Web:
    """HTTPS to one address, whatever DNS says, with the certificate checked."""

    def __init__(self, options: argparse.Namespace, ca: str | None = None) -> None:
        self.address, self.port, self.http_port = options.address, options.port, options.http_port
        self.site, self.api = options.site_domain, options.api_domain
        self.context = ssl.create_default_context(cafile=options.ca, cadata=ca)

    def connect(self, host: str) -> http.client.HTTPSConnection:
        connection = http.client.HTTPSConnection(host, timeout=60, context=self.context)
        raw = socket.create_connection((self.address, self.port), 60)
        connection.sock = self.context.wrap_socket(raw, server_hostname=host)
        return connection

    def send(self, host: str, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
        connection = self.connect(host)
        try:
            connection.request(method, path, body, headers or {})
            answer = connection.getresponse()
            return answer.status, answer.headers, answer.read()
        finally:
            connection.close()

    def call(self, method: str, path: str, body: bytes | None = None, **headers: str):
        names = {name.replace("_", "-"): value for name, value in headers.items()}
        return self.send(self.api, method, path, body, names)


def make_pdf() -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 200] >>",
    ]
    pdf, offsets = b"%PDF-1.4\n", []
    for number, content in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%b\nendobj\n" % (number, content)
    table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    size = len(objects) + 1
    return pdf + b"xref\n0 %d\n0000000000 65535 f \n%btrailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        size, table, size, len(pdf),
    )


def submit(web: Web) -> tuple[str, str]:
    """Upload a PDF and ask for it to be turned. Returns the job and its access token."""
    line = uuid4().hex
    body = (
        f'--{line}\r\nContent-Disposition: form-data; name="file"; filename="smoke.pdf"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode() + make_pdf() + f"\r\n--{line}--\r\n".encode()
    status, _, answer = web.call("POST", UPLOAD, body, Content_Type=f"multipart/form-data; boundary={line}")
    if status != 201:
        raise RuntimeError(f"upload answered {status}: {answer[:300]!r}")
    uploaded = json.loads(answer)["data"]
    request = {"file_id": uploaded["file_id"], "tool": "rotate-pdf", "parameters": {"angle": 90}}
    token = uploaded["access_token"]
    status, _, answer = web.call(
        "POST", JOBS, json.dumps(request).encode(), Content_Type="application/json", X_Access_Token=token
    )
    if status != 202:
        raise RuntimeError(f"job answered {status}: {answer[:300]!r}")
    return json.loads(answer)["data"]["job_id"], token


def finish(web: Web, job: str, token: str, seconds: float = 60) -> str:
    found = ""

    def ended() -> bool:
        nonlocal found
        found = json.loads(web.call("GET", f"{JOBS}/{job}", X_Access_Token=token)[2])["data"]["status"]
        return found in ("completed", "failed")

    wait_for(ended, seconds)
    return found


def ready(_: Web, __: argparse.Namespace) -> None:
    def state(service: str) -> str:
        found = container(service)["State"]
        return found.get("Health", {}).get("Status") or found["Status"]

    for service in SERVICES:
        wait_for(lambda name=service: state(name) in ("healthy", "running"), 120, 2)
        found = state(service)
        check(f"{service} is up", found in ("healthy", "running"), found)
    migrated = container("migrate")["State"]
    check("migrations succeeded", (migrated["Status"], migrated["ExitCode"]) == ("exited", 0), migrated["Status"])


def site(web: Web, _: argparse.Namespace) -> None:
    status, headers, home = web.send(web.site, "GET", "/")
    check("home page", status == 200 and b"ToolNest" in home, status)
    check("server software is not named", "Server" not in headers, headers.get("Server"))
    check("search engines are kept away", headers.get("X-Robots-Tag") == "noindex", headers.get("X-Robots-Tag"))
    check("pages are checked for changes", headers.get("Cache-Control") == "no-cache", headers.get("Cache-Control"))
    status, _, page = web.send(web.site, "GET", "/merge-pdf/")
    check("tool page", status == 200 and b"Merge PDF" in page, status)
    status, headers, _ = web.send(web.site, "GET", "/merge-pdf")
    check("address without a slash", status in (301, 302, 307, 308) and headers["Location"].endswith("/merge-pdf/"), status)
    asset = re.search(rb'/_next/static/[^"\\ ]+\.(?:js|css)', home)
    status, headers, _ = web.send(web.site, "GET", asset[0].decode() if asset else "/none")
    check("hashed files are cached", status == 200 and "immutable" in headers.get("Cache-Control", ""), status)
    status, headers, _ = web.send(web.site, "GET", "/toolnest.js")
    check("toolnest.js is checked for changes", status == 200 and headers.get("Cache-Control") == "no-cache", status)
    for path in ("/no-such-page/", "/fonts/", "/_next/static/no-such-file.js", "/.env", "/../../etc/passwd"):
        status, headers, body = web.send(web.site, "GET", path)
        # Caddy may answer a path that leaves the folder with 400 instead.
        check(f"nothing at {path}", status in (400, 404) and "immutable" not in headers.get("Cache-Control", ""), status)
    status, headers, body = web.send(web.site, "GET", "/no-such-page/")
    check("the site's own 404 page", status == 404 and b"<html" in body and "Server" not in headers, body[:80])
    plain = http.client.HTTPConnection(web.address, web.http_port, timeout=30)
    plain.request("GET", "/merge-pdf/", headers={"Host": web.site})
    answer = plain.getresponse()
    check("HTTP leads to HTTPS", answer.status == 308 and answer.headers["Location"].startswith("https://"), answer.status)

    status, headers, _ = web.call("GET", "/api/v1/health")
    check("API through Caddy", status == 200, status)
    check("API server software is not named", "Server" not in headers, headers.get("Server"))
    check("API docs are hidden", web.call("GET", "/docs")[0] == 404)
    check("diagnostics need a token", web.call("GET", "/api/v1/health/database")[0] == 401)
    origin = web.call("GET", "/api/v1/health", Origin=f"https://{web.site}")[1].get("Access-Control-Allow-Origin")
    check("the website may call the API", origin == f"https://{web.site}", origin)
    origin = web.call("GET", "/api/v1/health", Origin="https://stranger.example")[1].get("Access-Control-Allow-Origin")
    check("other websites may not", origin is None, origin)
    connection = web.connect(web.api)
    connection.putrequest("POST", UPLOAD)
    connection.putheader("Content-Length", "30000000")
    connection.endheaders()
    status = connection.getresponse().status
    connection.close()
    check("too large uploads are refused", status == 413, status)


def refused(web: Web, _: argparse.Namespace) -> None:
    for host, path in ((web.site, "/"), (web.api, "/api/v1/health")):
        status, _, body = web.send(host, "GET", path)
        check(f"{host} refuses other addresses", status == 403 and not body, status)


DIAGNOSTICS = """
import sys, urllib.error, urllib.request
from app.core.config import get_settings
token = get_settings().health_token.get_secret_value()
for name in sys.argv[1:]:
    request = urllib.request.Request("http://127.0.0.1:8000/api/v1/health/" + name, headers={"X-Health-Token": token})
    try:
        print(name, urllib.request.urlopen(request, timeout=10).status)
    except urllib.error.HTTPError as exc:
        print(name, exc.code)
"""


def pipeline(web: Web, options: argparse.Namespace) -> None:
    services = ("database", "redis", "storage", "cleanup", "queue", "usage", "failures")

    def diagnose() -> dict[str, str]:
        return dict(line.split() for line in inside("api", "python", "-c", DIAGNOSTICS, *services).splitlines())

    wait_for(lambda: diagnose()["cleanup"] == "200", 70, 2)
    found = diagnose()
    for service in services:
        check(f"diagnostic: {service}", found.get(service) == "200", found.get(service))

    job, token = submit(web)
    status = finish(web, job, token)
    check("job completes", status == "completed", status)
    path = f"{JOBS}/{job}/download"
    status, headers, result = web.call("GET", path, X_Access_Token=token)
    check("download", status == 200 and headers.get_content_type() == "application/pdf", status)
    turned = "import io, sys, pikepdf; pdf = pikepdf.open(io.BytesIO(sys.stdin.buffer.read())); print(pdf.pages[0].Rotate)"
    check("the page is turned", inside("worker", "python", "-c", turned, stdin=result, ok=False).strip() == "90")
    check("no download without the token", web.call("GET", path)[0] == 401)
    check("no download with another token", web.call("GET", path, X_Access_Token="x" * 43)[0] in (401, 404))
    check("delete", web.call("DELETE", f"{JOBS}/{job}", X_Access_Token=token)[0] == 204)
    check("deleted at once", web.call("GET", path, X_Access_Token=token)[0] == 404)
    if options.storage == "local":
        stored = "from pathlib import Path; print(sum(p.is_file() for p in Path('/var/lib/toolnest').rglob('*')))"
        check("cleanup deletes all files", wait_for(lambda: python_inside("cleanup", stored) == "0", 90, 2))


RESTRICTIONS = """
import ctypes, errno, os
libc = ctypes.CDLL(None, use_errno=True)
def refused(number, *arguments):
    return libc.syscall(ctypes.c_long(number), *map(ctypes.c_long, arguments)) < 0 and ctypes.get_errno() in (errno.EPERM, errno.ENOSYS)
print("keyrings", refused(250, 0, -3, 0))
print("namespaces", refused(272, 0x10000000))
print("mounts", refused(165, 0, 0, 0, 0, 0))
for name in ("/opt/toolnest/backend/app/new", "/etc/new", "/new"):
    try:
        open(name, "w").close(); print("write", False)
    except OSError as exc:
        print("write", exc.errno in (errno.EROFS, errno.EACCES))
print("root", os.getuid() != 0 and os.geteuid() != 0)
"""


def containers(_: Web, options: argparse.Namespace) -> None:
    """The restrictions Docker adds. Separate from the application's own isolation of PDF jobs."""
    everything = ""
    for service in (*SERVICES, "migrate"):
        found = container(service)
        everything += json.dumps(found)
        host, config = found["HostConfig"], found["Config"]
        proxy = service == "caddy"
        added = {name.removeprefix("CAP_") for name in host["CapAdd"] or []}
        rules = {
            "not privileged": not host["Privileged"],
            "read-only system": host["ReadonlyRootfs"],
            "no capabilities": host["CapDrop"] == ["ALL"] and added == ({"NET_BIND_SERVICE"} if proxy else set()),
            # Anything else here, such as seccomp=unconfined, would replace a default profile.
            "default security profiles": host["SecurityOpt"] == ["no-new-privileges:true"],
            "own namespaces": host["PidMode"] == "" and host["IpcMode"] == "private" and host["NetworkMode"] != "host",
            "no devices": not host["Devices"],
            "limits": host["Memory"] > 0 and host["MemorySwap"] == host["Memory"] and (host["PidsLimit"] or 0) > 0,
            "no Docker socket": not any("docker.sock" in mount.get("Source", "") for mount in found["Mounts"]),
            "not root": proxy or config["User"].split(":")[0] not in ("", "0", "root"),
            "ports": bool(host["PortBindings"]) == proxy,
        }
        broken = [name for name, kept in rules.items() if not kept]
        check(f"settings of {service}", not broken, broken)
    ports = set(container("caddy")["HostConfig"]["PortBindings"])
    check("only 80 and 443 are published", ports == {"80/tcp", "443/tcp"}, ports)
    limits = container("worker")["HostConfig"]
    check("worker limits", (limits["Memory"], limits["NanoCpus"], limits["PidsLimit"]) == (3584 * 2**20, 1_500_000_000, 128))
    check("worker memory in effect", inside("worker", "cat", "/sys/fs/cgroup/memory.max").strip() == str(3584 * 2**20))
    settings = python_inside("worker", "from app.core.config import get_settings as g; print(g().worker_threads, g().job_memory_limit_mb)")
    threads, job = map(int, settings.split())
    check("worker memory fits its threads", threads * job + 512 <= 3584, settings)

    for service in SERVICES:
        status = dict(line.split(":\t", 1) for line in inside(service, "cat", "/proc/1/status").splitlines() if ":\t" in line)
        actual = (status["NoNewPrivs"], status["Seccomp"], int(status["CapEff"], 16))
        check(f"in effect in {service}", actual == ("1", "2", 1 << 10 if service == "caddy" else 0), actual)
    for service in APP_SERVICES:
        lines = python_inside(service, RESTRICTIONS).splitlines()
        refused_all = len(lines) == 7 and all(line.endswith("True") for line in lines)
        check(f"Docker refuses kernel features and writing in {service}", refused_all, lines)
        names = (
            "from pathlib import Path; found = [p.read_bytes() for p in Path('/proc').glob('[0-9]*/environ')]; "
            "print(any(n in e for e in found for n in (b'DATABASE_URL', b'HEALTH_TOKEN', b'R2_SECRET')))"
        )
        check(f"no secrets in the environment of {service}", python_inside(service, names) == "False")
        answer = python_inside(service, LEAKS)
        check(f"no secret values in the processes of {service}", re.fullmatch(r"[1-9]\d* secrets, 0 found", answer), answer)

    if options.secrets:
        everything += docker("compose", "logs", "--no-color")
        everything += docker("history", "--no-trunc", container("api")["Image"])
        values = {
            value
            for file in Path(options.secrets).iterdir()
            for value in re.findall(r"[0-9a-f]{32,}", file.read_text())
        }
        check("secrets were found to look for", len(values) >= 5, len(values))
        check("no secret in docker inspect, logs or image history", not any(value in everything for value in values))


# The values themselves, under whatever name. Prints only how many there are and how many were found.
LEAKS = """
from pathlib import Path
from urllib.parse import urlsplit
lines = [line.partition("=") for line in Path("/opt/toolnest/backend/.env").read_text().splitlines()]
values = {value.strip().strip("'\\"") for name, _, value in lines if name.strip() in
          ("DATABASE_URL", "REDIS_URL", "HEALTH_TOKEN", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")}
values |= {urlsplit(value).password for value in values if "://" in value}
values = {value.encode() for value in values if value}
places = b""
for entry in Path("/proc").glob("[0-9]*"):
    for name in ("environ", "cmdline"):
        try:
            places += (entry / name).read_bytes() + b"\\0"
        except OSError:
            pass
print(f"{len(values)} secrets, {sum(value in places for value in values)} found")
"""


REACH = """
import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), 4).close(); print("yes")
except OSError:
    print("no")
"""


def reaches(service: str, host: str, port: int) -> bool:
    if service in (*APP_SERVICES, "migrate"):
        return inside(service, "python", "-c", REACH, host, str(port)).strip() == "yes"
    return inside(service, "sh", "-c", f"nc -z -w 4 {host} {port} && echo yes || echo no").strip() == "yes"


def network(_: Web, options: argparse.Namespace) -> None:
    # Known answers first, so that a broken check cannot look like a closed network.
    check("control: postgres reaches itself", reaches("postgres", "127.0.0.1", 5432))
    check("control: redis reaches itself", reaches("redis", "127.0.0.1", 6379))
    check("caddy reaches the API", reaches("caddy", "api", 8000))
    try:
        socket.create_connection(("1.1.1.1", 443), 5).close()
    except OSError:
        check("control: this computer reaches the internet", False)
    for service in APP_SERVICES:
        for target, port in (("postgres", 5432), ("redis", 6379)):
            check(f"{service} reaches {target}", reaches(service, target, port))
        expected = options.storage == "r2"
        check(f"{service} {'reaches' if expected else 'cannot reach'} the internet", reaches(service, "1.1.1.1", 443) == expected)
        if expected:
            check(f"{service} finds R2 by name", reaches(service, "r2.cloudflarestorage.com", 443))
    for service in ("postgres", "redis"):
        check(f"{service} cannot reach the internet", not reaches(service, "1.1.1.1", 443))
        address = next(iter(container(service)["NetworkSettings"]["Networks"].values()))["IPAddress"]
        check(f"caddy cannot reach {service}", not reaches("caddy", address, 5432 if service == "postgres" else 6379))
        networks = [name.split("_", 1)[-1] for name in container(service)["NetworkSettings"]["Networks"]]
        check(f"{service} is on the internal network only", networks == ["data"], networks)


ACCOUNT = """
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError
from app.core.config import get_settings
engine = create_engine(get_settings().database_url.get_secret_value())
def attempt(statement):
    with engine.connect() as connection:
        try:
            connection.execute(text(statement))
        except ProgrammingError as exc:
            return exc.orig.sqlstate
        finally:
            connection.rollback()
    return "allowed"
for statement in ("SELECT 1 FROM files", "SELECT 1 FROM jobs FOR UPDATE", "CREATE TABLE extra (id int)", "ALTER TABLE files ADD extra int",
                  "DROP TABLE jobs", "TRUNCATE files, jobs", "CREATE ROLE extra", "SELECT pg_read_file('/etc/passwd')"):
    print(attempt(statement), statement, sep="|")
"""


def database(_: Web, __: argparse.Namespace) -> None:
    for line in python_inside("api", ACCOUNT).splitlines():
        result, statement = line.split("|", 1)
        # 42501 means "insufficient privilege", so another mistake cannot pass as a refusal.
        expected = "allowed" if "FROM files" in statement or "FROM jobs" in statement else "42501"
        check(f"application account, {statement}", result == expected, result)


def limits(_: Web, options: argparse.Namespace) -> None:
    """Two visitors, one of whom claims a new address with every request."""
    ca = Path(options.ca).read_text() if options.ca else ""

    def ask(visitor: str, count: int) -> str:
        command = ("python", "/smoke_test.py", "--address", "caddy", "--requests", str(count))
        domains = ("--site-domain", options.site_domain, "--api-domain", options.api_domain)
        return docker("compose", "exec", "-T", "-e", f"SMOKE_CA={ca}", visitor, *command, *domains).strip()

    for _attempt in range(3):
        first, second, again = ask("visitor-a", 600), ask("visitor-b", 1), ask("visitor-a", 1)
        if again == "429":
            break
        # A new minute began in between, so the answers prove nothing: try again.
    check("forged addresses do not avoid the limit", first == "429" and again == "429", (first, again))
    check("another visitor has a limit of their own", second == "401", second)


def requests(web: Web, count: int) -> None:
    """Part of "limits", inside a visitor's container. Prints the last status, stopping at 429."""
    connection, status = web.connect(web.api), 0
    for number in range(count):
        forged = f"198.51.{number // 250}.{number % 250 + 1}"
        connection.request("GET", f"{JOBS}/{uuid4()}", headers={"X-Forwarded-For": forged, "X-Real-IP": forged, "Forwarded": f"for={forged}"})
        answer = connection.getresponse()
        answer.read()
        status = answer.status
        if status == 429:
            break
    print(status)


KILL = """
import os, signal
from pathlib import Path
for entry in Path("/proc").glob("[0-9]*"):
    if int(entry.name) not in (1, os.getpid()) and b"app.worker" in (entry / "cmdline").read_bytes().split(b"\\0"):
        os.kill(int(entry.name), signal.SIGKILL)
"""


def recovery(web: Web, _: argparse.Namespace) -> None:
    before = container("worker")["RestartCount"]
    python_inside("worker", KILL, ok=False)

    def restarted() -> bool:
        worker = container("worker")
        return worker["RestartCount"] > before and worker["State"]["Running"]

    check("a crashed worker is started again", wait_for(restarted, 60))
    status = finish(web, *submit(web))
    check("and does new work", status == "completed", status)

    docker("compose", "stop", "worker")
    code = container("worker")["State"]["ExitCode"]
    check("the worker stops cleanly", code == 0, code)
    job, token = submit(web)
    docker("compose", "restart", "redis")
    wait_for(lambda: container("redis")["State"]["Health"]["Status"] == "healthy", 60)
    docker("compose", "start", "worker")
    # Cleanup would send a lost message again only after 5 minutes, so this shows that Redis kept it.
    status = finish(web, job, token, 60)
    check("a waiting job survives a restart of Redis", status == "completed", status)


ESCAPES = """
import json, socket, sys, tempfile
from pathlib import Path
from app.core.config import load_settings
from app.worker import sandbox
from tests.integration.test_isolation import HOSTILE
found = {}
for protected in (False, True):
    with tempfile.TemporaryDirectory() as name, socket.create_server(("127.0.0.1", 0)) as server:
        job, secrets = Path(name, "job"), Path(name, "secrets")
        job.mkdir(); secrets.mkdir()
        (job / "input").write_bytes(b"input")
        for item in ("env", "overwrite", "empty", "delete", "move"):
            (secrets / item).write_text("secret")
        code = HOSTILE.format(protected=protected, secrets=str(secrets), port=server.getsockname()[1])
        sandbox.COMMAND = [sys.executable, "-P", "-c", code]
        settings = load_settings(_env_file=None, environment="production" if protected else "test",
            database_url="postgresql+psycopg://app:test@db.invalid:5432/app", redis_url="redis://redis.invalid:6379/0",
            health_token="only-for-this-test-0123456789abcdef")
        sandbox.run_tool(settings, "hostile", {}, job / "input", job / "output")
        found[protected] = json.loads((job / "output").read_text())
print(json.dumps([found[False], found[True]]))
"""


def escapes(_: Web, __: argparse.Namespace) -> None:
    """Who stops each escape attempt: Docker, or the application's own isolation.

    Without the application's isolation, an attempt that fails was stopped by the container. That
    is reported, not treated as an error, and never a reason to loosen the container. It only means
    that this attempt says nothing here about the application's isolation. The backend tests
    outside Docker (backend-tests.yml) show it for every attempt.
    """
    output = docker("compose", "run", "--rm", "-T", "tests", "python", "-c", ESCAPES)
    without, protected = json.loads(output.strip().splitlines()[-1])
    names = [name for name in without if name not in ("thread", "nice")]
    print("\n| Escape attempt | In the container, without the application's isolation | With it |\n| --- | --- | --- |")
    for name in names:
        stopped = "**blocked by the container**" if without[name] == "blocked" else "succeeded"
        print(f"| {name} | {stopped} | {protected[name]} |")
    by_docker = [name for name in names if without[name] == "blocked"]
    print(f"\nThe application's isolation is shown here for {len(names) - len(by_docker)} of {len(names)} attempts.")
    if by_docker:
        print(f"The container alone already stops: {', '.join(by_docker)}. For these, see the tests outside Docker.")
    print()
    escaped = [name for name in names if protected[name] != "blocked"]
    check("24 attempts were made", len(names) == 24, len(names))
    check("no attempt succeeds with the application's isolation", not escaped, escaped)


GROUPS = {
    group.__name__: group
    for group in (ready, site, refused, pipeline, containers, network, database, limits, recovery, escapes)
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("groups", nargs="*", metavar="group", help=", ".join(GROUPS))
    parser.add_argument("--site-domain", default=os.environ.get("SITE_DOMAIN"))
    parser.add_argument("--api-domain", default=os.environ.get("API_DOMAIN"))
    parser.add_argument("--address", default="127.0.0.1", help="where Caddy listens")
    parser.add_argument("--port", type=int, default=443)
    parser.add_argument("--http-port", type=int, default=80)
    parser.add_argument("--ca", help="certificate to trust, if Caddy made its own")
    parser.add_argument("--storage", choices=("local", "r2"), default="local")
    parser.add_argument("--secrets", help="folder with the secret files, to check that they stay secret")
    parser.add_argument("--requests", type=int, help=argparse.SUPPRESS)
    options = parser.parse_args()
    if unknown := set(options.groups) - set(GROUPS):
        parser.error(f"unknown group: {', '.join(sorted(unknown))}")
    if not options.groups and not options.requests:
        parser.error("name at least one group")
    web = Web(options, os.environ.get("SMOKE_CA") or None)
    if options.requests:
        requests(web, options.requests)
        return
    for name in options.groups:
        print(f"--- {name}", flush=True)
        try:
            GROUPS[name](web, options)
        except Exception as exc:
            # The other groups still run, and the result is a failure in any case.
            check(f"{name} ran to its end", False, f"{type(exc).__name__}: {exc}")
    print(f"\n{len(failures)} failed" if failures else "\nAll checks passed")
    sys.exit(bool(failures))


if __name__ == "__main__":
    main()
