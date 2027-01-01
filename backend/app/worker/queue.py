"""The queue. Messages carry only a job ID; the database holds everything else."""

import logging
from typing import Protocol
from uuid import UUID

import redis.exceptions
from dramatiq import Broker, Message
from dramatiq.brokers.redis import RedisBroker
from dramatiq.errors import BrokerError

from app.core.config import Settings
from app.core.logging import describe_exception
from app.redis.client import create_redis_client

logger = logging.getLogger(__name__)

QUEUE_NAME = "jobs"
ACTOR_NAME = "run_job"


class Queue(Protocol):
    def enqueue(self, job_id: UUID, delay_seconds: int = 0) -> bool:
        """Send a job to the workers. Returns False if that failed; cleanup sends it again."""

    def close(self) -> None: ...


def create_queue(settings: Settings) -> Queue:
    if settings.queue_provider == "cloud_tasks":
        from app.worker.cloud_tasks import CloudTasksQueue

        return CloudTasksQueue(settings)
    return JobQueue(create_broker(settings))


def create_broker(settings: Settings, namespace: str = "toolnest") -> Broker:
    # No middleware: retries and time limits are handled with the job's database record, so
    # that they survive losing Redis.
    return RedisBroker(client=create_redis_client(settings), middleware=[], namespace=namespace)


class JobQueue:
    def __init__(self, broker: Broker) -> None:
        self.broker = broker
        broker.declare_queue(QUEUE_NAME)

    def enqueue(self, job_id: UUID, delay_seconds: int = 0) -> bool:
        """Send a job to the workers.

        Returns False if Redis is unavailable. The job stays queued in the database and the
        cleanup process sends it again later.
        """
        message = Message(
            queue_name=QUEUE_NAME, actor_name=ACTOR_NAME, args=(str(job_id),), kwargs={}, options={}
        )
        try:
            self.broker.enqueue(message, delay=delay_seconds * 1000 or None)
        except (redis.exceptions.RedisError, BrokerError) as exc:
            logger.error(
                "Could not enqueue a job",
                extra={"fields": {"job_id": str(job_id), **describe_exception(exc)}},
            )
            return False
        return True

    def close(self) -> None:
        self.broker.close()
        if client := getattr(self.broker, "client", None):
            client.close()
