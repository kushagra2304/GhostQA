"""The job queue (RQ on Redis). A scan takes minutes, so the API only enqueues it;
a worker process picks it up. Each RQ job runs in its own forked process, which
gives one browser per run and keeps one crashing scan from taking others down."""

from __future__ import annotations

import uuid
from functools import lru_cache

from redis import Redis
from rq import Queue

from ghostqa_api.config import get_settings

JOB_TIMEOUT_S = 2 * 3600


@lru_cache
def get_redis() -> Redis:
    return Redis.from_url(get_settings().redis_url)


def get_queue(redis: Redis | None = None) -> Queue:
    return Queue(get_settings().queue_name, connection=redis or get_redis())


def enqueue_run(queue: Queue, run_id: uuid.UUID, first: bool = False) -> str:
    """Queue a scan. `first` puts it at the front, ahead of the scans already waiting."""
    job = queue.enqueue(
        "worker.jobs.process_run",
        str(run_id),
        job_id=f"run-{run_id}",
        at_front=first,
        job_timeout=JOB_TIMEOUT_S,
        result_ttl=24 * 3600,
        failure_ttl=7 * 24 * 3600,
        description=f"GhostQA scan {run_id}",
    )
    return job.id
