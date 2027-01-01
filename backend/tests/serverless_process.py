"""Runs the real API or worker service with Google, and perhaps storage, on this machine.

``python -m tests.serverless_process api|worker PORT``, with the settings in the environment.
Only addresses are replaced, which the settings rightly insist to be Google's and https.
"""

import functools
import os
import sys
import time

import uvicorn

from app.core import config
from app.services import cleanup
from app.worker import auth, cloud_tasks, runner


def main(name: str, port: str) -> None:
    google = os.environ["FAKE_GOOGLE_URL"]
    cloud_tasks.CloudTasksQueue = functools.partial(
        cloud_tasks.CloudTasksQueue, api=google, metadata=google
    )
    auth.KEYS_URL = f"{google}/certs"
    settings = config.get_settings()
    if storage := os.environ.get("FAKE_S3_URL"):
        settings = settings.model_copy(update={"r2_endpoint_url": storage})
    if os.environ.get("FORGET_LINKS"):
        # Otherwise an upload stays until its link has expired, too long for browser tests.
        cleanup.SETTLE_SECONDS = -settings.transfer_link_seconds
    if os.environ.get("STALL"):
        runner.run_tool = lambda *_, **__: time.sleep(600)
    if name == "worker":
        from app.worker.http import create_app
    else:
        from app.main import create_app
    uvicorn.run(create_app(settings), host="0.0.0.0", port=int(port), log_config=None)  # noqa: S104


if __name__ == "__main__":
    main(*sys.argv[1:])
