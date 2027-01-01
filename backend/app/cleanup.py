"""Cleanup process: ``python -m app.cleanup`` once, or with ``--interval 60`` continuously."""

import argparse
import logging
import signal
import threading

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import Database
from app.redis.client import create_redis_client
from app.services.cleanup import Cleaner
from app.services.heartbeat import record_cleanup
from app.storage.factory import create_storage
from app.worker.queue import create_queue

logger = logging.getLogger("app.cleanup")


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete expired files and recover jobs.")
    parser.add_argument("--interval", type=int, help="repeat every this many seconds")
    interval = parser.parse_args().interval

    settings = get_settings()
    configure_logging(settings)
    database = Database(settings)
    queue = create_queue(settings)
    cleaner = Cleaner(settings, database, create_storage(settings), queue)
    redis = create_redis_client(settings) if settings.redis_url else None

    stopping = threading.Event()
    for name in ("SIGINT", "SIGTERM"):
        signal.signal(getattr(signal, name), lambda *_: stopping.set())
    failed = False
    try:
        while not stopping.is_set():
            try:
                failed = not cleaner.run().succeeded
                if not failed:
                    record_cleanup(database if redis is None else redis)
            except Exception as exc:
                failed = True
                logger.error("Cleanup failed", exc_info=exc)
            if not interval:
                break
            stopping.wait(interval)
    finally:
        if redis is not None:
            redis.close()
        queue.close()
        database.close()
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
