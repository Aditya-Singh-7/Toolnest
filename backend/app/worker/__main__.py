"""Worker process: ``python -m app.worker``."""

import logging
import signal
import threading

import dramatiq

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import Database
from app.storage.factory import create_storage
from app.worker.queue import ACTOR_NAME, QUEUE_NAME, JobQueue, create_broker
from app.worker.runner import JobRunner

logger = logging.getLogger("app.worker")


def create_worker(
    settings: Settings, queue: JobQueue, runner: JobRunner, *, poll_ms: int = 1000
) -> dramatiq.Worker:
    dramatiq.actor(runner.run, broker=queue.broker, actor_name=ACTOR_NAME, queue_name=QUEUE_NAME)
    return dramatiq.Worker(
        queue.broker, worker_threads=settings.worker_threads, worker_timeout=poll_ms
    )


def main() -> None:
    settings = get_settings()
    configure_logging(settings)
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
