"""Live view: a WebSocket per run, fed by Redis pub/sub.

    worker --publish--> Redis channel --subscribe--> this endpoint --send--> dashboard

On connect the client gets the recent events (so a page opened mid-run catches
up), then every new event as it happens. Browsers cannot set headers on a
WebSocket, so the login token comes as ?token=. Screenshot keys are turned into
signed links before sending.
"""

from __future__ import annotations

import asyncio
import json
import uuid

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from ghostqa_api import events
from ghostqa_api.config import get_settings
from ghostqa_api.db import session_factory
from ghostqa_api.files import signed_url
from ghostqa_api.models import Run
from ghostqa_api.runs import FINISHED
from ghostqa_api.security import read_token

router = APIRouter(tags=["live"])
PING_EVERY_S = 15


def async_redis() -> aioredis.Redis:
    """Overridden in tests."""
    return aioredis.Redis.from_url(get_settings().redis_url)


def sessions():
    """Overridden in tests."""
    return session_factory()


def _run_status(run_id: uuid.UUID, user_id: uuid.UUID | None) -> str | None:
    """The run's status if this user owns it, else None."""
    with sessions()() as db:
        run = db.get(Run, run_id)
        if run is None or user_id is None or run.project.user_id != user_id:
            return None
        return run.status


def decorate(event: dict) -> dict:
    if event.get("screenshot_key"):
        event["screenshot_url"] = signed_url(event["screenshot_key"])
    return event


@router.websocket("/runs/{run_id}/live")
async def live(ws: WebSocket, run_id: uuid.UUID, token: str = ""):
    status = await run_in_threadpool(_run_status, run_id, read_token(token))
    if status is None:
        await ws.close(code=4404, reason="Run not found")
        return
    await ws.accept()
    redis = async_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(events.channel(run_id))  # subscribe first, then replay: no gap
    try:
        for raw in await redis.lrange(events.replay_key(run_id), 0, -1):
            await ws.send_json(decorate(json.loads(raw)))
        if status in FINISHED:
            await ws.send_json({"type": "status", "status": status, "run_id": str(run_id), "final": True})
            return
        idle = 0.0
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message is None:
                idle += 1.0
                if idle >= PING_EVERY_S:
                    idle = 0.0
                    await ws.send_json({"type": "ping"})
                    # Belt and braces: if we somehow missed the final event, check the database.
                    if await run_in_threadpool(_run_status, run_id, read_token(token)) in FINISHED:
                        return
                continue
            idle = 0.0
            event = decorate(json.loads(message["data"]))
            await ws.send_json(event)
            if event.get("type") == "status" and event.get("status") in FINISHED:
                return
    except (WebSocketDisconnect, RuntimeError):
        pass  # the browser went away
    finally:
        await pubsub.unsubscribe()
        await pubsub.aclose()
        await redis.aclose()
        try:
            await ws.close()
        except RuntimeError:
            pass
        await asyncio.sleep(0)
