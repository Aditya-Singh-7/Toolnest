"""A small stand-in for an S3-compatible service, reached over real HTTP.

The storage adapter and boto3 run unchanged against it, so requests are really signed, sent, retried
and interrupted. It imitates only what the adapter uses, and is no proof of how R2 behaves.
"""

import re
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

BUCKET = "bucket"


class FakeS3(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: str = "127.0.0.1", port: int = 0, origin: str = "") -> None:
        super().__init__((address, port), _Handler)
        # The website that browsers may use it from, like the CORS rules of a bucket.
        self.origin = origin
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.requests: list[tuple[str, str, dict[str, str]]] = []
        # Answers for the next requests: an (HTTP status, code) pair, "cut" to stop in the middle
        # of the content, "lost" to do the work but never answer, or None for a normal answer.
        self.trouble: list[tuple[int, str] | str | None] = []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def handle_error(self, *_) -> None:
        """Clients that go away are part of the tests."""


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: FakeS3

    def log_message(self, *_) -> None:
        pass

    def _answer(self, status: int, body: bytes = b"", kind="application/xml", cut=False) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", kind)
        if status == 206:
            self.send_header("Content-Range", self._range)
        if self.server.origin and self.headers.get("Origin") == self.server.origin:
            self.send_header("Access-Control-Allow-Origin", self.server.origin)
            self.send_header("Access-Control-Allow-Methods", "GET, PUT")
            self.send_header("Access-Control-Allow-Headers", "content-type, if-none-match")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body[: len(body) // 2] if cut else body)
        if cut:
            self.close_connection = True

    def _error(self, status: int, code: str) -> None:
        self._answer(
            status, f"<Error><Code>{code}</Code><Message>detail</Message></Error>".encode()
        )

    def _handle(self) -> None:
        if self.command == "OPTIONS":
            return self._answer(204)
        if self.path == "/count":
            # For the browser tests, which must see that nothing is left.
            return self._answer(200, str(len(self.server.objects)).encode(), "text/plain")
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.server.requests.append((self.command, self.path, dict(self.headers)))
        trouble = self.server.trouble.pop(0) if self.server.trouble else None
        if isinstance(trouble, tuple):
            return self._error(*trouble)
        query = parse_qs(urlsplit(self.path).query)
        if "X-Amz-Signature" in query:
            # The real service compares a signature. Here the signed headers must only be present.
            signed = query["X-Amz-SignedHeaders"][0].split(";")
            if any(name not in self.headers for name in signed):
                return self._error(403, "SignatureDoesNotMatch")
        elif not self.headers.get("Authorization", "").startswith("AWS4-HMAC-SHA256 Credential="):
            return self._error(403, "AccessDenied")
        _, bucket, key = self.path.split("?")[0].split("/", 2)
        if bucket != BUCKET:
            return self._error(404, "NoSuchBucket")
        objects = self.server.objects
        if self.command == "PUT":
            if self.headers.get("If-None-Match") == "*" and key in objects:
                return self._error(412, "PreconditionFailed")
            objects[key] = (body, self.headers["Content-Type"])
            if trouble == "lost":
                self.close_connection = True
                return None
            return self._answer(200)
        if self.command == "DELETE":
            objects.pop(key, None)
            return self._answer(204)
        if key not in objects:
            return self._error(404, "NoSuchKey")
        body, kind = objects[key]
        if wanted := re.fullmatch(r"bytes=-(\d+)", self.headers.get("Range", "")):
            part = body[-int(wanted[1]) :]
            self._range = f"bytes {len(body) - len(part)}-{len(body) - 1}/{len(body)}"
            return self._answer(206, part, kind)
        return self._answer(200, body, kind, cut=trouble == "cut")

    do_GET = do_HEAD = do_PUT = do_DELETE = do_OPTIONS = _handle


@contextmanager
def run_fake_s3(**options):
    with FakeS3(**options) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
