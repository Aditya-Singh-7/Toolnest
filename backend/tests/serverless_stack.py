"""The whole serverless version on this machine, for browser tests and measurements.

``python -m tests.serverless_stack`` needs DATABASE_URL, CORS_ORIGINS and HEALTH_TOKEN. Google is
always a stand-in. Storage is one too, unless R2_BUCKET is set.

    API_PORT, S3_PORT   where browsers reach them on localhost (18000 and 19000)
    WORKERS             how many worker instances, each with one job at a time (1)
    STACK_DIR           an empty folder for logs and work files (required)
"""

import contextlib
import itertools
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

import urllib3

from app.core.config import BACKEND_DIR
from tests.fake_google import run_fake_google
from tests.fake_s3 import run_fake_s3

WORKER = "https://worker.example"
TASKS = "tasks@project.iam.gserviceaccount.com"
SCHEDULER = "scheduler@project.iam.gserviceaccount.com"
DEFAULTS = {
    "ENVIRONMENT": "development",
    "QUEUE_PROVIDER": "cloud_tasks",
    "TASKS_QUEUE": "projects/p/locations/l/queues/q",
    "WORKER_URL": WORKER,
    "TASKS_SERVICE_ACCOUNT": TASKS,
    "SCHEDULER_SERVICE_ACCOUNT": SCHEDULER,
    "TRANSFER_MODE": "presigned",
    "STORAGE_PROVIDER": "r2",
    "WORKER_THREADS": "1",
}


def main() -> None:
    api_port, s3_port = os.environ.get("API_PORT", "18000"), os.environ.get("S3_PORT", "19000")
    count = int(os.environ.get("WORKERS", "1"))
    folder = Path(os.environ["STACK_DIR"])
    logs = folder / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    ports = [str(18100 + number) for number in range(count)]
    http = urllib3.PoolManager(retries=False)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    with contextlib.ExitStack() as stack:
        google = stack.enter_context(run_fake_google(f"http://127.0.0.1:{ports[0]}", count))
        if count > 1:
            # Cloud Run gives a request to an instance that is free.
            google.workers = itertools.cycle(f"http://127.0.0.1:{port}" for port in ports)
        environment = DEFAULTS | os.environ | {"FAKE_GOOGLE_URL": google.url}
        environment |= {"WORK_DIR": str(folder / "work"), "LOCAL_STORAGE_DIR": str(folder / "none")}
        if "R2_BUCKET" not in os.environ:
            origin = environment["CORS_ORIGINS"]
            stack.enter_context(run_fake_s3(address="0.0.0.0", port=int(s3_port), origin=origin))  # noqa: S104
            environment |= {
                "FAKE_S3_URL": f"http://localhost:{s3_port}",
                "R2_ENDPOINT_URL": "https://replaced.r2.cloudflarestorage.com",
                "R2_BUCKET": "bucket",
                "R2_ACCESS_KEY_ID": "test",
                "R2_SECRET_ACCESS_KEY": "test",
            }

        def start(name: str, *command: str) -> subprocess.Popen:
            log = stack.enter_context((logs / f"{name}.log").open("ab"))
            process = subprocess.Popen(  # noqa: S603
                [sys.executable, "-m", *command], cwd=BACKEND_DIR, env=environment, stdout=log
            )
            stack.callback(process.wait, 15)
            stack.callback(process.terminate)
            return process

        assert start("migrations", "alembic", "upgrade", "head").wait(60) == 0
        processes = [start("api", "tests.serverless_process", "api", api_port)]
        for port in ports:
            processes.append(start(f"worker-{port}", "tests.serverless_process", "worker", port))
        while not stop.wait(2):
            if any(process.poll() is not None for process in processes):
                sys.exit("A process has ended")
            # What Cloud Scheduler does, only more often.
            token = google.token(SCHEDULER, WORKER)
            with contextlib.suppress(urllib3.exceptions.HTTPError):
                http.request(
                    "POST",
                    f"http://127.0.0.1:{ports[0]}/internal/cleanup",
                    headers={"Authorization": f"Bearer {token}"},
                )


if __name__ == "__main__":
    main()
