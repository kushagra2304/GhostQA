"""Live run events over Redis: pub/sub for whoever is watching now (the Phase 4 live
view), plus a short replay list so a page opened mid-run can catch up."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from redis import Redis

REPLAY_LENGTH = 300
REPLAY_TTL_S = 24 * 3600


def channel(run_id: uuid.UUID | str) -> str:
    return f"ghostqa:run:{run_id}:events"


def replay_key(run_id: uuid.UUID | str) -> str:
    return f"ghostqa:run:{run_id}:replay"


def stop_key(run_id: uuid.UUID | str) -> str:
    return f"ghostqa:run:{run_id}:stop"


def publish(redis: Redis, run_id: uuid.UUID | str, type_: str, data: dict) -> None:
    """type_: status | step | finding."""
    event = json.dumps({"type": type_, "run_id": str(run_id), "at": datetime.now(UTC).isoformat(), **data})
    pipe = redis.pipeline()
    pipe.publish(channel(run_id), event)
    pipe.rpush(replay_key(run_id), event)
    pipe.ltrim(replay_key(run_id), -REPLAY_LENGTH, -1)
    pipe.expire(replay_key(run_id), REPLAY_TTL_S)
    pipe.execute()


def replay(redis: Redis, run_id: uuid.UUID | str) -> list[dict]:
    return [json.loads(e) for e in redis.lrange(replay_key(run_id), 0, -1)]


def request_stop(redis: Redis, run_id: uuid.UUID | str) -> None:
    redis.set(stop_key(run_id), "1", ex=REPLAY_TTL_S)


def stop_requested(redis: Redis, run_id: uuid.UUID | str) -> bool:
    return bool(redis.exists(stop_key(run_id)))
