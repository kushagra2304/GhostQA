"""The run state machine and crash detection.

    queued -> running -> done | failed | stopped
    queued -> stopped | failed

Every status change goes through `transition`, which is a single conditional
UPDATE (`... WHERE status IN (allowed sources)`), so two workers can never both
claim one run and a finished run can never be reopened.

Crash detection: a running worker writes `heartbeat_at` every few seconds. If a
worker dies (killed, out of memory, machine gone) its heartbeat stops, and
`reap_stale_runs` marks the run failed. Nothing stays "running" forever.
"""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from ghostqa_api.models import Run

QUEUED, RUNNING, DONE, FAILED, STOPPED = "queued", "running", "done", "failed", "stopped"
FINISHED = {DONE, FAILED, STOPPED}
ALLOWED_FROM: dict[str, set[str]] = {
    RUNNING: {QUEUED},
    DONE: {RUNNING},
    FAILED: {QUEUED, RUNNING},
    STOPPED: {QUEUED, RUNNING},
}


class InvalidTransition(Exception):
    pass


def now() -> datetime:
    return datetime.now(UTC)


def transition(db: Session, run_id: uuid.UUID, new: str, *, only_from: set[str] | None = None, **fields) -> bool:
    """Atomically move a run to `new` if its current status allows it. Returns False if it did not.

    `only_from` narrows the allowed starting states (e.g. the API may stop a queued run itself,
    but a running run is stopped by its worker after the current step).
    """
    if new not in ALLOWED_FROM:
        raise InvalidTransition(f"cannot move a run to {new!r}")
    sources = ALLOWED_FROM[new] & only_from if only_from is not None else ALLOWED_FROM[new]
    values = {"status": new, **fields}
    if new in FINISHED:
        values.setdefault("finished_at", now())
    result = db.execute(update(Run).where(Run.id == run_id, Run.status.in_(sources)).values(**values))
    db.commit()
    return result.rowcount == 1


def claim(db: Session, run_id: uuid.UUID, worker_id: str) -> bool:
    """queued -> running for exactly one worker."""
    t = now()
    return transition(db, run_id, RUNNING, worker_id=worker_id, started_at=t, heartbeat_at=t)


def reap_stale_runs(db: Session, stale_after_s: int) -> list[uuid.UUID]:
    """Mark running runs whose worker stopped sending heartbeats as failed."""
    cutoff = now() - timedelta(seconds=stale_after_s)
    stale = db.scalars(
        update(Run)
        .where(Run.status == RUNNING, Run.heartbeat_at < cutoff)
        .values(
            status=FAILED,
            finished_at=now(),
            stop_reason="worker_lost",
            error=f"The worker running this scan stopped responding (no heartbeat for {stale_after_s}s). "
            "Retry the run to start it again.",
        )
        .returning(Run.id)
    ).all()
    db.commit()
    return list(stale)


class Heartbeat:
    """Background thread that keeps a run's heartbeat fresh while a worker processes it."""

    def __init__(self, sessions: sessionmaker[Session], run_id: uuid.UUID, interval_s: float):
        self.sessions = sessions
        self.run_id = run_id
        self.interval_s = interval_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"heartbeat-{run_id}", daemon=True)

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_s):
            try:
                with self.sessions() as db:
                    db.execute(
                        update(Run).where(Run.id == self.run_id, Run.status == RUNNING).values(heartbeat_at=now())
                    )
                    db.commit()
            except Exception:  # a missed beat is fine; the next one retries
                pass

    def __enter__(self) -> Heartbeat:
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


class Reaper:
    """Runs reap_stale_runs every few seconds in a background thread (started by the API)."""

    def __init__(self, sessions: sessionmaker[Session], stale_after_s: int, every_s: float = 10.0, on_reap=None):
        self.sessions = sessions
        self.stale_after_s = stale_after_s
        self.every_s = every_s
        self.on_reap = on_reap
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="run-reaper", daemon=True)

    def _loop(self) -> None:
        while not self._stop.wait(self.every_s):
            try:
                with self.sessions() as db:
                    for run_id in reap_stale_runs(db, self.stale_after_s):
                        if self.on_reap:
                            self.on_reap(run_id)
            except Exception:
                pass

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
