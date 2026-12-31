"""The queue job a worker runs for one scan: `process_run(run_id)`.

    claim the run (queued -> running)  ->  heartbeat thread on
    explore with a fresh browser       ->  each step: save Step row, upload screenshot, publish live event
    upload video / HAR / reports       ->  save findings, final status, publish status event

If the process dies, the heartbeat stops and the API's reaper marks the run failed.
"""

from __future__ import annotations

import os
import shutil
import socket
import tempfile
import traceback
import uuid
from pathlib import Path

from ghostqa_api import events, llm_keys
from ghostqa_api.config import get_settings
from ghostqa_api.db import session_factory
from ghostqa_api.models import Finding as FindingRow
from ghostqa_api.models import Run, Step
from ghostqa_api.queue import get_redis
from ghostqa_api.runs import DONE, FAILED, RUNNING, STOPPED, Heartbeat, claim, transition
from ghostqa_api.storage import Storage, get_storage
from worker.agent.runlog import RunLog, StepRecord

WORKER_ID = os.environ.get("GHOSTQA_WORKER_ID") or f"{socket.gethostname()}:{os.getpid()}"


def make_decider(model: str, api_key: str | None = None):
    """The explorer for a run. AI models use `api_key`: the run owner's key, or the server's (llm_keys)."""
    if model == "crawler":
        from worker.agent.crawler import CrawlDecider

        return CrawlDecider(), None
    from dataclasses import replace

    from ghostqa_api.llm_keys import NO_KEY
    from worker.agent.llm import LLMFormJudge, OpenRouterDecider
    from worker.config import LLMSettings, fallback_models

    if not api_key:
        raise RuntimeError(NO_KEY)
    settings = replace(LLMSettings.from_env(model), api_key=api_key)
    decider = OpenRouterDecider(settings, fallbacks=fallback_models(settings.model))
    return decider, LLMFormJudge(decider)


def _action_target(step: StepRecord) -> str | None:
    a = step.action
    return step.element or a.get("url") or a.get("text")


def project_test_accounts(project) -> list:
    """The project's first two test accounts (user A, user B), for the access-control checks."""
    from ghostqa_api.security import decrypt_secret
    from worker.security import Account

    creds = sorted(project.credentials, key=lambda c: c.created_at)[:2]
    return [Account(label=c.label, username=c.username, password=decrypt_secret(c.password_encrypted)) for c in creds]


def process_run(run_id: str, *, sessions=None, redis=None, storage: Storage | None = None) -> str:
    """Run one scan end to end. Returns the final status. Dependencies are injectable for tests."""
    from worker.agent.loop import Explorer, explore
    from worker.browser.session import BrowserSession
    from worker.config import Budget

    rid = uuid.UUID(run_id)
    sessions = sessions or session_factory()
    redis = redis or get_redis()
    storage = storage or get_storage()
    settings = get_settings()

    with sessions() as db:
        if not claim(db, rid, WORKER_ID):
            return "skipped"  # stopped before it started, or another worker has it
        run = db.get(Run, rid)
        base_url, model, mode = run.project.base_url, run.model, run.mode
        api_key, _ = llm_keys.key_for(run.project.user, run.project)
        accounts = project_test_accounts(run.project) if mode == "security" else []
        budget = Budget(max_steps=run.max_steps, max_cost_usd=run.max_cost_usd)
    events.publish(redis, rid, "status", {"status": RUNNING, "worker": WORKER_ID})

    prefix = f"runs/{rid}"
    workdir = Path(tempfile.mkdtemp(prefix="ghostqa-"))
    final, error, log = FAILED, None, None
    try:
        with Heartbeat(sessions, rid, settings.heartbeat_s), sessions() as db:
            decider, judge = make_decider(model, api_key)

            def on_step(log: RunLog, step: StepRecord) -> None:
                key = None
                if step.screenshot:
                    key = storage.put_file(f"{prefix}/{step.screenshot}", log.dir / step.screenshot)
                db.add(
                    Step(
                        run_id=rid,
                        index=step.index,
                        action=step.action["action"],
                        target=_action_target(step),
                        url=step.url,
                        screenshot_key=key,
                        llm_reasoning=step.action.get("reason"),
                        outcome=step.outcome,
                        duration_ms=step.duration_ms,
                    )
                )
                db.query(Run).filter(Run.id == rid).update(
                    {"steps_taken": step.index, "llm_cost_usd": log.llm_cost_usd}
                )
                db.commit()
                events.publish(
                    redis,
                    rid,
                    "step",
                    {
                        "index": step.index,
                        "url": step.url,
                        "action": step.action,
                        "element": step.element,
                        "outcome": step.outcome,
                        "screenshot_key": key,
                        "cost_usd": log.llm_cost_usd,
                    },
                )
                for title in step.new_findings:
                    events.publish(redis, rid, "finding", {"title": title, "step": step.index})

            run_dir = workdir / str(rid)
            with BrowserSession(base_url, record_dir=run_dir) as session:
                explorer = Explorer(
                    session,
                    decider,
                    budget,
                    workdir,
                    run_id=str(rid),
                    on_step=on_step,
                    judge=judge,
                    should_stop=lambda: events.stop_requested(redis, rid),
                    security=mode == "security",
                    accounts=accounts,
                )
                log = explore(base_url, explorer)
            _upload_artifacts(storage, prefix, log.dir)
            _save_findings(db, storage, rid, prefix, log.dir)
            final = {"done": DONE, "stopped": STOPPED}.get(log.status, FAILED)
            error = log.error
    except Exception as e:  # anything unexpected: the run fails with the reason, the worker lives on
        error = f"{type(e).__name__}: {e}"
        traceback.print_exc()
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    with sessions() as db:
        fields = {"error": error, "artifacts_prefix": prefix}
        if log is not None:
            fields.update(
                stop_reason=log.stop_reason,
                steps_taken=len(log.steps),
                pages_visited=len(log.pages_visited),
                findings_count=log.findings_count,
                llm_cost_usd=log.llm_cost_usd + log.judge_cost_usd,
                notes=log.security_notes,
            )
        if not transition(db, rid, final, **fields):
            final = db.get(Run, rid).status  # e.g. the reaper already failed it
    events.publish(redis, rid, "status", {"status": final, "error": error})
    return final


def _upload_artifacts(storage: Storage, prefix: str, run_dir: Path) -> None:
    for path in run_dir.rglob("*"):
        rel = path.relative_to(run_dir).as_posix()
        if path.is_file() and not rel.startswith("screenshots/"):  # step screenshots were uploaded live
            name = "video/run.webm" if rel.startswith("video/") and path.suffix == ".webm" else rel
            storage.put_file(f"{prefix}/{name}", path)


def _save_findings(db, storage: Storage, rid: uuid.UUID, prefix: str, run_dir: Path) -> None:
    import json

    path = run_dir / "findings.json"
    if not path.exists():
        return
    for f in json.loads(path.read_text(encoding="utf-8")):
        details = {
            k: f.get(k)
            for k in (
                "url",
                "request",
                "status",
                "href",
                "src",
                "element",
                "selector",
                "message",
                "duration_ms",
                "occurrences",
                "video_offset_s",
                "judged_by",
                "why",
                "fixes",
            )
        }
        db.add(
            FindingRow(
                run_id=rid,
                ref=f["id"],
                type=f["detector"],
                category=f["category"],
                severity=f["severity"],
                title=f["title"],
                description=f["description"],
                page=f["page"],
                details=details,
                evidence_step_ids=f["evidence_steps"],
                evidence_files=[f"{prefix}/{f['screenshot']}"] if f.get("screenshot") else [],
                repro_steps=f["repro_steps"],
                fix_suggestion=f["fix_suggestion"],
            )
        )
    db.commit()
