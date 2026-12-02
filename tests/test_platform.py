"""Phase 3 platform: API, run state machine, crash detection, and the worker job.

Uses SQLite, fakeredis and in-memory storage, so no Docker is needed. The real
Postgres/Redis/RustFS stack is exercised by the docker-compose smoke test.
"""

import os
import time
import uuid
from datetime import timedelta

import fakeredis
import pytest
from fastapi.testclient import TestClient
from rq import Queue
from sqlalchemy import select

os.environ.setdefault("GHOSTQA_DISABLE_REAPER", "1")

from ghostqa_api import events  # noqa: E402
from ghostqa_api.db import (
    get_db,  # noqa: E402
    session_factory,  # noqa: E402
)
from ghostqa_api.deps import queue_dep, redis_dep, storage_dep  # noqa: E402
from ghostqa_api.main import app  # noqa: E402
from ghostqa_api.models import AuditLog, Base, Credential, Finding, Run, Step  # noqa: E402
from ghostqa_api.runs import (  # noqa: E402
    DONE,
    FAILED,
    QUEUED,
    RUNNING,
    STOPPED,
    Heartbeat,
    InvalidTransition,
    claim,
    now,
    reap_stale_runs,
    transition,
)
from ghostqa_api.security import decrypt_secret  # noqa: E402
from ghostqa_api.storage import MemoryStorage  # noqa: E402


@pytest.fixture
def env(tmp_path):
    url = f"sqlite:///{tmp_path / 'ghostqa.db'}"
    sessions = session_factory(url)
    Base.metadata.create_all(sessions.kw["bind"])
    redis = fakeredis.FakeRedis()
    queue = Queue("ghostqa", connection=redis)
    storage = MemoryStorage()

    def db_override():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides.update(
        {
            get_db: db_override,
            redis_dep: lambda: redis,
            queue_dep: lambda: queue,
            storage_dep: lambda: storage,
        }
    )
    with TestClient(app) as client:
        yield type(
            "Env", (), {"client": client, "sessions": sessions, "redis": redis, "queue": queue, "storage": storage}
        )
    app.dependency_overrides.clear()


def signup(client, email="a@example.com"):
    r = client.post("/auth/register", json={"email": email, "name": "A", "password": "password123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def make_project(client, auth, url="http://shop.test"):
    r = client.post("/projects", json={"name": "Shop", "base_url": url}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()


# --- auth and ownership ------------------------------------------------------------


def test_register_login_me(env):
    auth = signup(env.client)
    assert env.client.get("/auth/me", headers=auth).json()["email"] == "a@example.com"
    assert (
        env.client.post(
            "/auth/register", json={"email": "A@example.com", "name": "x", "password": "password123"}
        ).status_code
        == 409
    )
    assert env.client.post("/auth/login", json={"email": "a@example.com", "password": "nope-nope"}).status_code == 401
    assert env.client.post("/auth/login", json={"email": "a@example.com", "password": "password123"}).status_code == 200
    assert env.client.get("/auth/me").status_code == 401
    assert env.client.get("/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_projects_are_private(env):
    a, b = signup(env.client, "a@example.com"), signup(env.client, "b@example.com")
    p = make_project(env.client, a)
    assert env.client.get(f"/projects/{p['id']}", headers=b).status_code == 404
    assert env.client.get("/projects", headers=b).json() == []
    assert env.client.post(f"/projects/{p['id']}/runs", json={}, headers=b).status_code == 404
    r = env.client.patch(f"/projects/{p['id']}", json={"name": "Renamed"}, headers=a)
    assert r.json()["name"] == "Renamed"
    assert env.client.post("/projects", json={"name": "x", "base_url": "ftp://x"}, headers=a).status_code == 422


def test_credentials_are_encrypted_and_never_returned(env):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    r = env.client.post(
        f"/projects/{p['id']}/credentials",
        json={"label": "user A", "username": "alice@shop.test", "password": "s3cret!"},
        headers=auth,
    )
    assert r.status_code == 201 and "password" not in r.json()
    with env.sessions() as db:
        stored = db.scalar(select(Credential))
        assert stored.password_encrypted != "s3cret!" and decrypt_secret(stored.password_encrypted) == "s3cret!"


# --- runs through the API ----------------------------------------------------------


def test_start_run_enqueues_job_and_audits(env):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    r = env.client.post(f"/projects/{p['id']}/runs", json={"model": "crawler", "max_steps": 5}, headers=auth)
    assert r.status_code == 201
    run = r.json()
    assert run["status"] == QUEUED and run["model"] == "crawler"
    assert f"run-{run['id']}" in env.queue.job_ids
    assert events.replay(env.redis, run["id"])[0]["status"] == QUEUED
    with env.sessions() as db:
        log = db.scalar(select(AuditLog))
        assert log.action == "start_qa_scan" and log.target_url == "http://shop.test"
    assert env.client.post(f"/projects/{p['id']}/runs", json={"mode": "security"}, headers=auth).status_code == 400


def test_stop_queued_run_then_retry(env):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    run = env.client.post(f"/projects/{p['id']}/runs", json={"model": "crawler"}, headers=auth).json()
    assert env.client.post(f"/runs/{run['id']}/retry", headers=auth).status_code == 409  # not finished yet
    stopped = env.client.post(f"/runs/{run['id']}/stop", headers=auth).json()
    assert stopped["status"] == STOPPED and stopped["stop_reason"] == "user_stopped"
    assert env.client.post(f"/runs/{run['id']}/stop", headers=auth).status_code == 409
    retry = env.client.post(f"/runs/{run['id']}/retry", headers=auth).json()
    assert retry["status"] == QUEUED and retry["retry_of"] == run["id"]


def test_stop_running_run_sets_flag_for_worker(env):
    auth = signup(env.client)
    p = make_project(env.client, auth)
    run = env.client.post(f"/projects/{p['id']}/runs", json={"model": "crawler"}, headers=auth).json()
    with env.sessions() as db:
        assert claim(db, uuid.UUID(run["id"]), "w1")
    r = env.client.post(f"/runs/{run['id']}/stop", headers=auth).json()
    assert r["status"] == RUNNING and r["stop_requested"] is True
    assert events.stop_requested(env.redis, run["id"])


# --- state machine and crash detection -----------------------------------------------


def new_run(sessions, status=QUEUED):
    from ghostqa_api.models import Project, User

    with sessions() as db:
        user = User(email=f"{uuid.uuid4().hex}@x.test", name="u", password_hash="x")
        project = Project(user=user, name="p", base_url="http://shop.test")
        run = Run(project=project, model="crawler", status=status)
        db.add(run)
        db.commit()
        return run.id


def test_only_one_worker_can_claim_a_run(env):
    rid = new_run(env.sessions)
    with env.sessions() as db:
        assert claim(db, rid, "worker-1") is True
        assert claim(db, rid, "worker-2") is False
        assert db.get(Run, rid).worker_id == "worker-1"


def test_finished_runs_never_reopen(env):
    rid = new_run(env.sessions)
    with env.sessions() as db:
        assert claim(db, rid, "w")
        assert transition(db, rid, DONE)
        assert not transition(db, rid, FAILED)
        assert not claim(db, rid, "w")
        assert db.get(Run, rid).status == DONE
        with pytest.raises(InvalidTransition):
            transition(db, rid, QUEUED)


def test_reaper_fails_runs_whose_worker_went_silent(env):
    silent, alive = new_run(env.sessions), new_run(env.sessions)
    with env.sessions() as db:
        claim(db, silent, "dead-worker")
        claim(db, alive, "live-worker")
        db.get(Run, silent).heartbeat_at = now() - timedelta(seconds=120)
        db.commit()
        assert reap_stale_runs(db, stale_after_s=45) == [silent]
        db.expire_all()
        dead = db.get(Run, silent)
        assert dead.status == FAILED and dead.stop_reason == "worker_lost" and "heartbeat" in dead.error
        assert db.get(Run, alive).status == RUNNING


def test_heartbeat_keeps_a_run_fresh(env):
    rid = new_run(env.sessions)
    with env.sessions() as db:
        claim(db, rid, "w")
        first = db.get(Run, rid).heartbeat_at
    with Heartbeat(env.sessions, rid, interval_s=0.1):
        time.sleep(0.5)
    with env.sessions() as db:
        assert db.get(Run, rid).heartbeat_at > first


# --- findings ----------------------------------------------------------------------


def test_findings_filter_and_status(env):
    a, b = signup(env.client, "a@example.com"), signup(env.client, "b@example.com")
    p = make_project(env.client, a)
    run = env.client.post(f"/projects/{p['id']}/runs", json={"model": "crawler"}, headers=a).json()
    with env.sessions() as db:
        for ref, sev in (("F-001", "high"), ("F-002", "low")):
            db.add(
                Finding(
                    run_id=uuid.UUID(run["id"]),
                    ref=ref,
                    type="broken_link",
                    severity=sev,
                    title=ref,
                    description="d",
                    page="/",
                )
            )
        db.commit()
    found = env.client.get(f"/runs/{run['id']}/findings?severity=high", headers=a).json()
    assert [f["ref"] for f in found] == ["F-001"]
    fid = found[0]["id"]
    assert env.client.patch(f"/findings/{fid}", json={"status": "dismissed"}, headers=b).status_code == 404
    assert env.client.patch(f"/findings/{fid}", json={"status": "dismissed"}, headers=a).json()["status"] == "dismissed"
    assert env.client.get(f"/runs/{run['id']}/findings?status=open", headers=a).json()[0]["ref"] == "F-002"
    assert env.client.get(f"/artifacts?key=runs/{run['id']}/video/run.webm", headers=a).status_code == 200
    assert env.client.get(f"/artifacts?key=runs/{run['id']}/video/run.webm", headers=b).status_code == 404
    assert env.client.get("/artifacts?key=other/thing", headers=a).status_code == 404


# --- the worker job, end to end with a real browser ------------------------------------------


def queued_run_for(env, site_url, max_steps=8):
    auth = signup(env.client)
    p = make_project(env.client, auth, url=site_url.rsplit("/", 1)[0])
    return env.client.post(
        f"/projects/{p['id']}/runs", json={"model": "crawler", "max_steps": max_steps}, headers=auth
    ).json()["id"]


def test_process_run_end_to_end(env, site_url):
    from worker.jobs import process_run

    os.environ["AGENT_DOCTOR_DISABLED"] = "1"
    rid = queued_run_for(env, site_url)
    final = process_run(rid, sessions=env.sessions, redis=env.redis, storage=env.storage)
    assert final == DONE
    with env.sessions() as db:
        run = db.get(Run, uuid.UUID(rid))
        assert run.status == DONE and run.steps_taken >= 2 and run.finished_at and run.worker_id
        steps = db.scalars(select(Step).where(Step.run_id == run.id)).all()
        assert steps and all(s.screenshot_key in env.storage.objects for s in steps if s.screenshot_key)
        findings = db.scalars(select(Finding).where(Finding.run_id == run.id)).all()
        assert any(f.type == "broken_link" and f.details["href"] == "/old-page.html" for f in findings)
    keys = set(env.storage.objects)
    assert {
        f"runs/{rid}/run.json",
        f"runs/{rid}/findings.json",
        f"runs/{rid}/network.har",
        f"runs/{rid}/video/run.webm",
    } <= keys
    kinds = [e["type"] for e in events.replay(env.redis, rid)]
    assert kinds[:2] == ["status", "status"] and "step" in kinds and kinds[-1] == "status"
    assert events.replay(env.redis, rid)[-1]["status"] == DONE
    assert process_run(rid, sessions=env.sessions, redis=env.redis, storage=env.storage) == "skipped"


def test_process_run_honours_stop(env, site_url):
    from worker.jobs import process_run

    os.environ["AGENT_DOCTOR_DISABLED"] = "1"
    rid = queued_run_for(env, site_url)
    events.request_stop(env.redis, rid)  # pressed Stop just as it started
    assert process_run(rid, sessions=env.sessions, redis=env.redis, storage=env.storage) == STOPPED
    with env.sessions() as db:
        run = db.get(Run, uuid.UUID(rid))
        assert run.stop_reason == "user_stopped" and run.steps_taken == 0


def test_process_run_failure_is_recorded(env, site_url, monkeypatch):
    import worker.jobs as jobs

    def broken(model):
        raise RuntimeError("model provider is down")

    monkeypatch.setattr(jobs, "make_decider", broken)
    rid = queued_run_for(env, site_url)
    assert jobs.process_run(rid, sessions=env.sessions, redis=env.redis, storage=env.storage) == FAILED
    with env.sessions() as db:
        assert "model provider is down" in db.get(Run, uuid.UUID(rid)).error
