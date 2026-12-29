"""The complete pipeline (API, queue, worker, storage) assembled for tests."""

import io
import time
import zlib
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


def make_photo(size: tuple[int, int] = (1600, 1200), mode: str = "RGB") -> bytes:
    """A noisy JPEG of high quality, as large as a photo from a camera would be."""
    from PIL import Image

    channels = [Image.effect_noise(size, 30 + 10 * index) for index in range(len(mode))]
    photo = Image.merge(mode, channels) if len(channels) > 1 else channels[0]
    buffer = io.BytesIO()
    photo.save(buffer, "JPEG", quality=95)
    return buffer.getvalue()


def make_photo_pdf(photo: bytes | None = None, size=(1600, 1200), space="/DeviceRGB", **extra):
    """A PDF with text and one photo on its first page, and an empty turned second page."""
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(400, 300))
    image = pdf.make_stream(
        photo if photo is not None else make_photo(size),
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Image,
        Width=size[0],
        Height=size[1],
        ColorSpace=pikepdf.Name(space),
        BitsPerComponent=8,
        Filter=pikepdf.Name.DCTDecode,
        **extra,
    )
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica
    )
    page.Resources = pikepdf.Dictionary(
        XObject=pikepdf.Dictionary(Photo=image), Font=pikepdf.Dictionary(F1=font)
    )
    page.Contents = pdf.make_stream(
        b"q 400 0 0 300 0 0 cm /Photo Do Q BT /F1 12 Tf 20 20 Td (Selectable text) Tj ET"
    )
    pdf.add_blank_page(page_size=(300, 500)).rotate(90, relative=False)
    pdf.docinfo["/Title"] = "My title"
    with pdf.open_outline() as outline:
        outline.root.append(pikepdf.OutlineItem("Chapter", 1))
    buffer = io.BytesIO()
    pdf.save(buffer)
    return buffer.getvalue()


def make_large_photo(size: tuple[int, int] = (8000, 6000)) -> bytes:
    """A JPEG with as many pixels as the best phone cameras give: 48 million by default."""
    from PIL import Image

    buffer = io.BytesIO()
    small = Image.effect_noise((size[0] // 5, size[1] // 5), 40)
    small.resize(size).convert("RGB").save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def add_photo(content: bytes, photo: bytes, size: tuple[int, int]) -> bytes:
    """Show a second photo, /Second, on the first page of a file from make_photo_pdf."""
    buffer = io.BytesIO()
    with pikepdf.open(io.BytesIO(content)) as pdf:
        images = pdf.pages[0].Resources.XObject
        second = pdf.make_stream(photo, dict(images.Photo.items()))
        second.Width, second.Height = size
        images.Second = second
        pdf.save(buffer)
    return buffer.getvalue()


def make_inflating_pdf(megabytes: int) -> bytes:
    """A small valid PDF with a compressed object stream that inflates to the given size.

    The first page refers to an object in that stream as /Marker, so a test can see if it is lost.
    """
    packer = zlib.compressobj(1)
    packed = packer.compress(b"6 0 ")
    packed += b"".join(packer.compress(b" " * 2**20) for _ in range(megabytes))
    packed += packer.compress(b"<</Kept true>>") + packer.flush()
    bodies = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 200]/Resources<<>>/Marker 6 0 R>>",
        b"<</Type/ObjStm/N 1/First 4/Filter/FlateDecode/Length %d>>stream\n%b\nendstream"
        % (len(packed), packed),
    ]
    content, table = b"%PDF-1.5\n", bytes(6)
    for number, body in enumerate(bodies, 1):
        table += b"\x01" + len(content).to_bytes(4, "big") + b"\x00"
        content += b"%d 0 obj\n%b\nendobj\n" % (number, body)
    start = len(content)
    table += b"\x01" + start.to_bytes(4, "big") + b"\x00"
    table += b"\x02" + (4).to_bytes(4, "big") + b"\x00"
    header = b"<</Type/XRef/Size 7/W[1 4 1]/Root 1 0 R/Length %d>>" % len(table)
    content += b"5 0 obj\n%bstream\n%b\nendstream\nendobj\n" % (header, table)
    return content + b"startxref\n%d\n%%%%EOF" % start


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

    def submit(
        self, content: bytes | None = None, tool="rotate-pdf", **parameters: object
    ) -> tuple[str, dict]:
        """Upload a file and create a job. Returns the job ID and access headers."""
        uploaded = self.upload(content).json()["data"]
        headers = {"X-Access-Token": uploaded["access_token"]}
        response = self.create(uploaded["file_id"], headers, tool, **parameters)
        assert response.status_code == 202, response.text
        return response.json()["data"]["job_id"], headers

    def create(self, file_id: str, headers: dict, tool="rotate-pdf", **parameters: object):
        defaults = {"angle": 90} if tool == "rotate-pdf" else {}
        body = {
            "file_id": file_id,
            "tool": tool,
            "parameters": defaults | parameters,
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
