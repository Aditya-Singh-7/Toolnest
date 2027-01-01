"""Worker process: ``python -m app.worker``."""

import logging
import signal
import threading

import dramatiq

from app.core.config import ConfigurationError, Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import Database
from app.storage.factory import create_storage
from app.tools import isolation
from app.worker import sandbox
from app.worker.queue import ACTOR_NAME, QUEUE_NAME, JobQueue, create_broker
from app.worker.runner import JobRunner

logger = logging.getLogger("app.worker")


# The longest pause between two looks at an idle queue. It adds directly to every visitor's wait,
# and each look is only a small request to Redis.
POLL_MS = 100


def create_worker(
    settings: Settings, queue: JobQueue, runner: JobRunner, *, poll_ms: int = POLL_MS
) -> dramatiq.Worker:
    dramatiq.actor(runner.run, broker=queue.broker, actor_name=ACTOR_NAME, queue_name=QUEUE_NAME)
    return dramatiq.Worker(
        queue.broker, worker_threads=settings.worker_threads, worker_timeout=poll_ms
    )


def check_isolation(settings: Settings) -> None:
    if settings.isolation == "cloud_run_sandbox":
        sandbox.check_cloud_run_sandbox(settings)
        return
    if isolation.is_supported():
        return
    problem = (
        "PDF processing cannot be isolated: it needs Linux 6.2 or newer on x86-64, with Landlock"
    )
    if settings.is_production:
        raise ConfigurationError(problem)
    logger.warning(problem)


def main() -> None:
    settings = get_settings()
    configure_logging(settings)
    if settings.queue_provider != "redis":
        raise ConfigurationError("With Cloud Tasks the worker is app.worker.http")
    check_isolation(settings)
    database = Database(settings)
    queue = JobQueue(create_broker(settings))
    runner = JobRunner(settings, database, create_storage(settings), queue)
    worker = create_worker(settings, queue, runner)

    stopping = threading.Event()
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: stopping.set())

    worker.start()
    logger.info("Worker started", extra={"fields": {"threads": settings.worker_threads}})
    # Waiting with a timeout lets Python handle signals on Windows.
    while not stopping.wait(0.5):
        pass
    logger.info("Worker stopping; finishing current jobs")
    worker.stop(timeout=(settings.job_timeout_seconds + 30) * 1000)
    queue.close()
    database.close()
    logger.info("Worker stopped")


if __name__ == "__main__":
    main()
