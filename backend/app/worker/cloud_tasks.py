"""The queue as a service: Google Cloud Tasks calls the private worker for every job.

Uses the plain HTTP interface. Google's own client would bring gRPC, which makes an API instance
start much slower, for this one request.
"""

import base64
import json
import logging
import threading
import time
from datetime import timedelta
from uuid import UUID

import urllib3
from urllib3.util import Retry, Timeout

from app.core.config import Settings
from app.core.logging import describe_exception
from app.db.models import utcnow

logger = logging.getLogger(__name__)

API = "https://cloudtasks.googleapis.com"
# Only reachable from inside Google Cloud, and only over HTTP.
METADATA = "http://metadata.google.internal"
TOKEN_PATH = "/computeMetadata/v1/instance/service-accounts/default/token"  # noqa: S105
RUN_JOB_PATH = "/internal/jobs/run"
# How long Cloud Tasks waits for the worker. Longer than a job may take with its transfers.
DISPATCH_SECONDS = 300


class CloudTasksQueue:
    def __init__(self, settings: Settings, api: str = API, metadata: str = METADATA) -> None:
        self._url = f"{api}/v2/{settings.tasks_queue}/tasks"
        self._worker_url = settings.worker_url
        self._caller = settings.tasks_service_account
        self._token_url = metadata + TOKEN_PATH
        self._http = urllib3.PoolManager(
            maxsize=10, timeout=Timeout(connect=3, read=7), retries=Retry(total=0)
        )
        self._lock = threading.Lock()
        self._token = ""
        self._token_until = 0.0

    def _authorization(self) -> str:
        with self._lock:
            if time.monotonic() >= self._token_until:
                response = self._http.request(
                    "GET", self._token_url, headers={"Metadata-Flavor": "Google"}
                )
                if response.status != 200:
                    raise urllib3.exceptions.HTTPError(f"metadata server: {response.status}")
                answer = response.json()
                self._token = answer["access_token"]
                self._token_until = time.monotonic() + max(0, answer["expires_in"] - 120)
            return f"Bearer {self._token}"

    def enqueue(self, job_id: UUID, delay_seconds: int = 0) -> bool:
        """Send a job to the worker. See Queue."""
        body = base64.b64encode(json.dumps({"job_id": str(job_id)}).encode()).decode()
        # Without a name: a name would only prevent duplicates, which are harmless, and costs time.
        task = {
            "httpRequest": {
                "url": self._worker_url + RUN_JOB_PATH,
                "httpMethod": "POST",
                "headers": {"Content-Type": "application/json"},
                "body": body,
                "oidcToken": {
                    "serviceAccountEmail": self._caller,
                    "audience": self._worker_url,
                },
            },
            "dispatchDeadline": f"{DISPATCH_SECONDS}s",
        }
        if delay_seconds:
            due = utcnow() + timedelta(seconds=delay_seconds)
            task["scheduleTime"] = due.strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            response = self._http.request(
                "POST",
                self._url,
                headers={"Authorization": self._authorization()},
                json={"task": task},
            )
            if response.status != 200:
                # The status only: the answer can repeat the request.
                raise urllib3.exceptions.HTTPError(f"Cloud Tasks: {response.status}")
        except (urllib3.exceptions.HTTPError, ValueError, KeyError, TypeError) as exc:
            status = getattr(locals().get("response"), "status", None)
            logger.error(
                "Could not enqueue a job",
                extra={
                    "fields": {"job_id": str(job_id), "status": status, **describe_exception(exc)}
                },
            )
            return False
        return True

    def close(self) -> None:
        self._http.clear()
