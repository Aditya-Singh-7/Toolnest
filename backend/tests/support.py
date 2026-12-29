"""The complete pipeline (API, queue, worker, storage) assembled for tests."""

import io
import time
from contextlib import contextmanager
from dataclasses import dataclass

import pikepdf
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import Database
from app.main import create_app
from app.services.cleanup import Cleaner
from app.storage.local import LocalStorage
from app.worker.__main__ import create_worker
from app.worker.queue import JobQueue
from app.worker.runner import JobRunner


def make_pdf(rotations: tuple[int, ...] = (0,), **save_options: object) -> bytes:
    """A PDF whose pages have distinct widths (100, 101, ...) and the given rotations."""
    pdf = pikepdf.new()
    for index, rotation in enumerate(rotations):
        page = pdf.add_blank_page(page_size=(100 + index, 200))
        if rotation:
            page.rotate(rotation, relative=False)
    buffer = io.BytesIO()
    pdf.save(buffer, **save_options)
    return buffer.getvalue()


def read_pages(content: bytes) -> list[tuple[int, int]]:
    """Return (width, rotation) for each page."""
    with pikepdf.open(io.BytesIO(content)) as pdf:
        return [(int(page.mediabox[2]), int(page.obj.get("/Rotate", 0))) for page in pdf.pages]


@dataclass
class Pipeline:
    settings: Settings
    database: Database
    queue: JobQueue
    storage: LocalStorage
    app: FastAPI
    client: TestClient

    @property
    def runner(self) -> JobRunner:
        return JobRunner(self.settings, self.database, self.storage, self.queue)

    @property
    def cleaner(self) -> Cleaner:
        return Cleaner(self.settings, self.database, self.storage, self.queue)

    @contextmanager
    def worker(self):
        worker = create_worker(self.settings, self.queue, self.runner, poll_ms=50)
        worker.start()
        try:
            yield worker
        finally:
            worker.stop(timeout=30_000)

    def upload(self, content: bytes | None = None, name="doc.pdf", mime="application/pdf"):
        content = make_pdf() if content is None else content
        return self.client.post("/api/v1/files/upload", files={"file": (name, content, mime)})

    def submit(self, content: bytes | None = None, **parameters: object) -> tuple[str, dict]:
        """Upload a file and create a rotate job. Returns the job ID and access headers."""
        uploaded = self.upload(content).json()["data"]
        headers = {"X-Access-Token": uploaded["access_token"]}
        response = self.create(uploaded["file_id"], headers, **parameters)
        assert response.status_code == 202, response.text
        return response.json()["data"]["job_id"], headers

    def create(self, file_id: str, headers: dict, **parameters: object):
        body = {
            "file_id": file_id,
            "tool": "rotate-pdf",
            "parameters": {"angle": 90} | parameters,
        }
        return self.client.post("/api/v1/jobs", json=body, headers=headers)

    def status(self, job_id: str, headers: dict) -> dict:
        response = self.client.get(f"/api/v1/jobs/{job_id}", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def download(self, job_id: str, headers: dict):
        return self.client.get(f"/api/v1/jobs/{job_id}/download", headers=headers)

    def wait(self, job_id: str, headers: dict, seconds: float = 30) -> dict:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            job = self.status(job_id, headers)
            if job["status"] in ("completed", "failed"):
                return job
            time.sleep(0.05)
        raise AssertionError(f"Job did not finish: {job}")


@contextmanager
def open_pipeline(settings: Settings, database: Database, queue: JobQueue):
    """Run the API with the given database and queue in place of its own."""
    app = create_app(settings)
    for name in ("database", "queue"):
        getattr(app.state, name).close()
    app.state.database, app.state.queue = database, queue
    with TestClient(app) as client:
        yield Pipeline(settings, database, queue, app.state.storage, app, client)
