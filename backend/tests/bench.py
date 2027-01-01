"""Measures the whole way of a job, step by step. Used for SERVERLESS_PERFORMANCE_REPORT.md.

``python -m tests.bench API_URL LOG_FOLDER [--tools rotate-pdf,...] [--sizes 1,5] [--runs 5]
[--parallel 1]``. The API may run in either TRANSFER_MODE. It needs high limits per visitor, and the
folder the log of each worker. Prints a line per tool and size: medians, and the slowest 5 %.
"""

import argparse
import io
import json
import os
import random
import statistics
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pikepdf
import urllib3
from PIL import Image

MB = 2**20
PARAMETERS = {
    "rotate-pdf": {"angle": 90},
    "compress-pdf": {"level": "balanced"},
    "extract-pdf-pages": {"pages": "1"},
    "delete-pdf-pages": {"pages": "1"},
}
STEPS = ("link", "upload", "create", "waited", "load", "process", "store", "database")


def make_scan(megabytes: float) -> bytes:
    """Pages with a photo each, as phones and scanners make them, up to about this size."""
    image = Image.effect_noise((1240, 1754), 40).convert("RGB")
    jpeg = io.BytesIO()
    image.save(jpeg, "JPEG", quality=80)
    # The limit is 25 MiB including everything else.
    count = max(1, int(megabytes * MB * 0.97 / len(jpeg.getvalue())))
    with pikepdf.new() as pdf:
        for number in range(count):
            page = pdf.add_blank_page(page_size=(595, 842))
            photo = pikepdf.Stream(
                pdf,
                jpeg.getvalue() + b"%d" % number,
                Type=pikepdf.Name.XObject,
                Subtype=pikepdf.Name.Image,
                Width=1240,
                Height=1754,
                ColorSpace=pikepdf.Name.DeviceRGB,
                BitsPerComponent=8,
                Filter=pikepdf.Name.DCTDecode,
            )
            page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(P=photo))
            page.Contents = pikepdf.Stream(pdf, b"q 595 0 0 842 0 0 cm /P Do Q")
        return save(pdf)


def make_text(pages: int) -> bytes:
    """Many pages of text: small, but with many objects."""
    words = [f"word{number}" for number in range(500)]
    with pikepdf.new() as pdf:
        font = pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica
        )
        font = pdf.make_indirect(font)
        for _ in range(pages):
            page = pdf.add_blank_page(page_size=(595, 842))
            page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F=font))
            lines = (" ".join(random.choices(words, k=10)) for _ in range(50))  # noqa: S311
            text = "".join(f"({line}) Tj T* " for line in lines)
            page.Contents = pikepdf.Stream(pdf, f"BT /F 9 Tf 12 TL 40 800 Td {text}ET".encode())
        return save(pdf)


def save(pdf: pikepdf.Pdf) -> bytes:
    target = io.BytesIO()
    pdf.save(target)
    return target.getvalue()


class Bench:
    def __init__(self, api: str, logs: Path) -> None:
        self.api, self.logs = f"{api}/api/v1", logs
        self.http = urllib3.PoolManager(maxsize=50, retries=False, timeout=120)

    def ask(self, method: str, path: str, wanted: int, **options) -> dict:
        answer = self.http.request(method, self.api + path, **options)
        if answer.status != wanted:
            raise RuntimeError(f"{method} {path}: {answer.status} {answer.data[:200]}")
        return answer.json()["data"] if answer.data else {}

    def one(self, tool: str, content: bytes) -> dict:
        begin = last = time.perf_counter()
        times = {}

        def lap(name: str) -> None:
            nonlocal last
            now = time.perf_counter()
            times[name], last = (now - last) * 1000, now

        if self.presigned:
            body = {"filename": "a.pdf", "size_bytes": len(content)}
            upload = self.ask("POST", "/files/uploads", 201, json=body)
            lap("link")
            answer = self.http.request(
                "PUT", upload["upload_url"], body=content, headers=upload["upload_headers"]
            )
            if answer.status != 200:
                raise RuntimeError(f"upload: {answer.status}")
        else:
            part = {"file": ("a.pdf", content, "application/pdf")}
            upload = self.ask("POST", "/files/upload", 201, fields=part)
        lap("upload")
        headers = {"X-Access-Token": upload["access_token"]}
        body = {"file_id": upload["file_id"], "tool": tool, "parameters": PARAMETERS[tool]}
        job = self.ask("POST", "/jobs", 202, json=body, headers=headers)["job_id"]
        lap("create")
        while True:
            state = self.ask("GET", f"/jobs/{job}", 200, headers=headers)
            if state["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        lap("job")
        if state["status"] == "completed":
            if self.presigned:
                link = self.ask("GET", f"/jobs/{job}/download-link", 200, headers=headers)
                result = self.http.request("GET", link["url"])
            else:
                result = self.http.request(
                    "GET", f"{self.api}/jobs/{job}/download", headers=headers
                )
            if result.status != 200 or not result.data.startswith(b"%PDF-"):
                raise RuntimeError(f"download: {result.status}")
            lap("download")
        times["total"] = (time.perf_counter() - begin) * 1000
        self.ask("DELETE", f"/jobs/{job}", 204, headers=headers)
        code = (state["error"] or {}).get("code", "completed")
        return {"job": job, "code": code, "times": times}

    def worker_times(self) -> dict[str, dict]:
        """What the workers measured themselves, by job."""
        found = defaultdict(dict)
        for log in self.logs.glob("worker*.log"):
            for line in log.read_text(encoding="utf-8").splitlines():
                if '"job_id"' in line:
                    entry = json.loads(line)
                    found[entry["job_id"]] |= {
                        name.removesuffix("_ms"): value
                        for name, value in entry.items()
                        if name.endswith("_ms")
                    }
        return found


def cpu_seconds() -> float | None:
    """Of everything in this container, if it runs in the one that is measured."""
    try:
        text = Path("/sys/fs/cgroup/cpu.stat").read_text()
        return int(text.split()[1]) / 1e6
    except OSError:
        return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("api")
    parser.add_argument("logs", type=Path)
    parser.add_argument("--tools", default="rotate-pdf")
    parser.add_argument("--sizes", default="1,5,10,25", help="MB of scans, or tN for N text pages")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--parallel", type=int, default=1)
    options = parser.parse_args()
    bench = Bench(options.api, options.logs)
    bench.presigned = os.environ.get("TRANSFER_MODE", "presigned") == "presigned"
    for size in options.sizes.split(","):
        content = make_text(int(size[1:])) if size[0] == "t" else make_scan(float(size))
        bench.one("rotate-pdf", content)  # Not counted: fills caches.
        for tool in options.tools.split(","):
            cpu, begin = cpu_seconds(), time.perf_counter()
            with ThreadPoolExecutor(options.parallel) as pool:
                results = list(pool.map(lambda _: bench.one(tool, content), range(options.runs)))  # noqa: B023
            seconds = time.perf_counter() - begin
            used = (cpu_seconds() - cpu) / options.runs if cpu is not None else None
            time.sleep(0.3)
            details = bench.worker_times()
            samples = defaultdict(list)
            for result in results:
                for name, value in (result["times"] | details[result["job"]]).items():
                    samples[name].append(value)
            totals = sorted(samples["total"])
            codes = [result["code"] for result in results]
            line = {
                "tool": tool,
                "size": f"{len(content) / MB:.1f} MB" + (" text" if size[0] == "t" else ""),
                "parallel": options.parallel,
                "codes": {code: codes.count(code) for code in set(codes)},
                "total_avg": round(statistics.mean(totals)),
                "total_median": round(statistics.median(totals)),
                "total_p95": round(totals[max(0, -(-len(totals) * 95 // 100) - 1)]),
                "jobs_per_minute": round(options.runs / seconds * 60, 1),
                "cpu_seconds": used and round(used, 2),
            }
            for name in (*STEPS, "job", "download"):
                if samples[name]:
                    line[name] = round(statistics.median(samples[name]))
            print(json.dumps(line), flush=True)


if __name__ == "__main__":
    main()
