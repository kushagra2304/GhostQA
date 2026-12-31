"""Deletes old scan files (screenshots, video, network log), so storage does not fill up.

GHOSTQA_KEEP_FILES_DAYS sets how long a finished scan's files are kept: 7 days on the hosted
service, forever when self-hosted (0 = forever). The report itself stays: problems, steps and
numbers are rows in the database. Only the files go, and `Run.files_deleted_at` records when.

Two kinds of files are deleted:
- files of finished scans older than the limit;
- leftovers whose scan is no longer in the database, once they are that old too. Deleting a
  project removes its files straight away; this catches the ones that failed (storage was down).
"""

from __future__ import annotations

import logging
import os
import threading
import uuid
from collections.abc import Callable, Iterable
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from ghostqa_api.models import Finding, Run, Step
from ghostqa_api.runs import FINISHED, now
from ghostqa_api.storage import Storage
from worker.security.targets import hosted

log = logging.getLogger(__name__)


def keep_files_days() -> int:
    """0 means files are kept forever."""
    value = os.environ.get("GHOSTQA_KEEP_FILES_DAYS", "").strip()
    return max(0, int(value)) if value else (7 if hosted() else 0)


def run_prefix(run_id: uuid.UUID | str) -> str:
    return f"runs/{run_id}/"  # the final slash matters: without it, one id could match the start of another


def delete_run_files(storage: Storage, run_ids: Iterable[uuid.UUID]) -> None:
    """Best effort, for a project that was just deleted."""
    for run_id in run_ids:
        try:
            storage.delete_prefix(run_prefix(run_id))
        except Exception:
            log.warning("Could not delete the files of run %s", run_id, exc_info=True)


def delete_old_files(db: Session, storage: Storage, days: int) -> int:
    """Delete the files of scans that finished more than `days` ago. Returns how many scans were cleaned."""
    if days <= 0:
        return 0
    cutoff = now() - timedelta(days=days)
    old = db.scalars(
        select(Run.id).where(Run.status.in_(FINISHED), Run.finished_at < cutoff, Run.files_deleted_at.is_(None))
    ).all()
    cleaned = 0
    for run_id in old:
        try:
            storage.delete_prefix(run_prefix(run_id))
        except Exception:  # try this one again next time; do not hold up the others
            log.warning("Could not delete the files of run %s", run_id, exc_info=True)
            continue
        db.execute(update(Step).where(Step.run_id == run_id).values(screenshot_key=None))
        db.execute(update(Finding).where(Finding.run_id == run_id).values(evidence_files=[]))
        db.execute(update(Run).where(Run.id == run_id).values(files_deleted_at=now()))
        db.commit()
        cleaned += 1

    stored = set(storage.run_ids())  # listed before the database is read: a new scan is never "unknown"
    known = {str(i) for i in db.scalars(select(Run.id))}
    for run_id in stored - known:
        try:
            newest = storage.newest(run_prefix(run_id))
            if newest is not None and newest < cutoff:
                storage.delete_prefix(run_prefix(run_id))
                cleaned += 1
        except Exception:
            log.warning("Could not delete leftover files of run %s", run_id, exc_info=True)
    return cleaned


class Cleaner:
    """Runs delete_old_files every hour in a background thread (started by the API)."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        storage: Callable[[], Storage],  # called each time: storage may not be up yet when the API starts
        every_s: float = 3600,
        first_after_s: float = 60,
    ):
        self.sessions = sessions
        self.storage = storage
        self.every_s = every_s
        self.first_after_s = first_after_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="file-cleaner", daemon=True)

    def _loop(self) -> None:
        wait = self.first_after_s
        while not self._stop.wait(wait):
            wait = self.every_s
            try:
                with self.sessions() as db:
                    cleaned = delete_old_files(db, self.storage(), keep_files_days())
                if cleaned:
                    log.info("Deleted the files of %d old scans", cleaned)
            except Exception:
                log.warning("Cleaning up old files failed; trying again later", exc_info=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
