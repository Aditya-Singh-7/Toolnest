"""Stands in for Google: the metadata server, its public keys, and Cloud Tasks with its retries.

Delivers every task to a local worker with a signed token, as Cloud Tasks does.
"""

import base64
import itertools
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
import urllib3
from cryptography.hazmat.primitives.asymmetric import rsa

RETRY_SECONDS = 0.5


class FakeGoogle:
    def __init__(self, worker: str, max_dispatches: int) -> None:
        # Where tasks really go. They are addressed to the worker's public name.
        self.worker = worker
        self.workers = itertools.repeat(worker)
        # Each delivery: the job, when its task was created, when it was sent, and the answer.
        self.deliveries: list[dict] = []
        # How often each task is delivered. Cloud Tasks promises at least once, not exactly once.
        self.copies = 1
        self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._pool = ThreadPoolExecutor(max_dispatches)
        self._http = urllib3.PoolManager(maxsize=max_dispatches, retries=False)
        self.closed = threading.Event()

    def keys(self) -> dict:
        public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self._key.public_key()))
        return {"keys": [public | {"kid": "1", "use": "sig", "alg": "RS256"}]}

    def token(self, email: str, audience: str) -> str:
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": audience,
            "email": email,
            "email_verified": True,
            "iat": now,
            "exp": now + 3600,
        }
        return jwt.encode(claims, self._key, algorithm="RS256", headers={"kid": "1"})

    def accept(self, task: dict) -> None:
        for _ in range(self.copies):
            self._pool.submit(self._deliver, task, time.time())

    def _deliver(self, task: dict, created: float) -> None:
        if due := task.get("scheduleTime"):
            moment = datetime.strptime(due, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            self.closed.wait(max(0, moment.timestamp() - time.time()))
        request = task["httpRequest"]
        oidc = request["oidcToken"]
        body = base64.b64decode(request["body"])
        path = request["url"].removeprefix(oidc["audience"])
        while not self.closed.is_set():
            token = self.token(oidc["serviceAccountEmail"], oidc["audience"])
            sent = time.time()
            try:
                status = self._http.request(
                    request["httpMethod"],
                    next(self.workers) + path,
                    body=body,
                    headers=request["headers"] | {"Authorization": f"Bearer {token}"},
                    timeout=300,
                ).status
            except urllib3.exceptions.HTTPError:
                status = 0
            self.deliveries.append(
                json.loads(body) | {"created": created, "sent": sent, "status": status}
            )
            if 200 <= status < 300:
                return
            self.closed.wait(RETRY_SECONDS)

    def close(self) -> None:
        self.closed.set()
        self._pool.shutdown(wait=False, cancel_futures=True)


@contextmanager
def run_fake_google(worker: str, max_dispatches: int = 5, address: str = "127.0.0.1", port=0):
    google = FakeGoogle(worker, max_dispatches)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def _answer(self, body: dict, status: int = 200) -> None:
            content = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.path == "/certs":
                return self._answer(google.keys())
            if self.headers.get("Metadata-Flavor") != "Google":
                return self._answer({}, 403)
            return self._answer({"access_token": "local", "expires_in": 3600})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.headers.get("Authorization") != "Bearer local":
                return self._answer({}, 401)
            google.accept(body["task"])
            return self._answer({"name": "task"})

    with ThreadingHTTPServer((address, port), Handler) as server:
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}).start()
        google.url = f"http://{address}:{server.server_address[1]}"
        try:
            yield google
        finally:
            google.close()
            server.shutdown()
