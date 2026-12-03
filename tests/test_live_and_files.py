"""Phase 4 backend: the live WebSocket, signed file links (with Range), and the Markdown report."""

import time
import uuid

import pytest
from conftest import make_project, signup
from starlette.websockets import WebSocketDisconnect

from ghostqa_api import events
from ghostqa_api.files import signed_url
from ghostqa_api.models import Finding, Run
from ghostqa_api.runs import DONE, claim, transition
from ghostqa_api.security import create_token


def started_run(env):
    auth = signup(env.client)
    project = make_project(env.client, auth)
    run = env.client.post(f"/projects/{project['id']}/runs", json={"model": "crawler"}, headers=auth).json()
    token = auth["Authorization"].split()[1]
    return auth, token, run["id"]


def test_live_socket_replays_then_streams_and_closes_when_done(env):
    auth, token, rid = started_run(env)
    with env.sessions() as db:
        claim(db, uuid.UUID(rid), "w1")
    env.storage.put_bytes(f"runs/{rid}/screenshots/step-001.jpg", b"jpeg")
    events.publish(env.redis, rid, "step", {"index": 1, "screenshot_key": f"runs/{rid}/screenshots/step-001.jpg"})

    with env.client.websocket_connect(f"/runs/{rid}/live?token={token}") as ws:
        assert ws.receive_json()["status"] == "queued"  # replay
        step = ws.receive_json()
        assert step["type"] == "step" and step["screenshot_url"].startswith(f"/files/runs/{rid}/")
        assert env.client.get(step["screenshot_url"]).content == b"jpeg"  # link works without a login header

        events.publish(env.redis, rid, "finding", {"title": "Broken link -> /x (404)", "step": 2})
        assert ws.receive_json()["title"] == "Broken link -> /x (404)"
        events.publish(env.redis, rid, "status", {"status": DONE})
        assert ws.receive_json()["status"] == DONE
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()  # server closes after the final status


def test_live_socket_rejects_strangers(env):
    _, _, rid = started_run(env)
    other = signup(env.client, "b@example.com")["Authorization"].split()[1]
    for token in ("", "junk", other):
        with pytest.raises(WebSocketDisconnect) as e, env.client.websocket_connect(f"/runs/{rid}/live?token={token}"):
            pass
        assert e.value.code == 4404
    with (
        pytest.raises(WebSocketDisconnect),
        env.client.websocket_connect(f"/runs/{uuid.uuid4()}/live?token={create_token(uuid.uuid4())}"),
    ):
        pass


def test_live_socket_for_finished_run_sends_history_and_closes(env):
    _, token, rid = started_run(env)
    with env.sessions() as db:
        claim(db, uuid.UUID(rid), "w1")
        transition(db, uuid.UUID(rid), DONE)
    with env.client.websocket_connect(f"/runs/{rid}/live?token={token}") as ws:
        assert ws.receive_json()["status"] == "queued"
        final = ws.receive_json()
        assert final["final"] is True and final["status"] == DONE


def test_signed_links_expire_cannot_be_forged_and_support_ranges(env):
    env.storage.put_bytes("runs/abc/video/run.webm", bytes(range(100)))
    url = signed_url("runs/abc/video/run.webm")
    assert env.client.get(url).content == bytes(range(100))
    r = env.client.get(url, headers={"Range": "bytes=10-19"})
    assert r.status_code == 206 and r.content == bytes(range(10, 20))
    assert r.headers["content-range"] == "bytes 10-19/100" and r.headers["content-type"] == "video/webm"
    assert env.client.get(url, headers={"Range": "bytes=-5"}).content == bytes(range(95, 100))
    assert env.client.get(url.replace("run.webm", "other.webm")).status_code == 403  # sig bound to the key
    expired = signed_url("runs/abc/video/run.webm", ttl_s=-10)
    assert env.client.get(expired).status_code == 403
    assert env.client.get(f"/files/etc/passwd?exp={int(time.time()) + 60}&sig=x").status_code == 404


def test_run_files_and_markdown_report(env):
    auth, _, rid = started_run(env)
    env.storage.put_bytes(f"runs/{rid}/video/run.webm", b"v")
    with env.sessions() as db:
        run = db.get(Run, uuid.UUID(rid))
        run.artifacts_prefix = f"runs/{rid}"
        for ref, sev, status in (("F-001", "critical", "open"), ("F-002", "low", "dismissed")):
            db.add(
                Finding(
                    run_id=run.id,
                    ref=ref,
                    type="page_crash",
                    severity=sev,
                    title=f"Problem {ref}",
                    description="d",
                    page="/orders/1",
                    repro_steps=["Open /", "Click Buy"],
                    fix_suggestion="Fix it",
                    status=status,
                    evidence_files=[f"runs/{rid}/evidence/x.jpg"],
                )
            )
        db.commit()
    files = env.client.get(f"/runs/{rid}/files", headers=auth).json()
    assert files["video"].startswith(f"/files/runs/{rid}/video/run.webm") and files["network_har"] is None
    findings = env.client.get(f"/runs/{rid}/findings", headers=auth).json()
    assert findings[0]["evidence_urls"][0].startswith(f"/files/runs/{rid}/evidence/x.jpg")
    report = env.client.get(f"/runs/{rid}/report.md", headers=auth)
    assert report.headers["content-disposition"].startswith("attachment;")
    text = report.text
    assert "# GhostQA report: Shop" in text and "1 open (1 critical), 1 dismissed" in text
    assert text.index("F-001") < text.index("F-002 [low] Problem F-002 (dismissed)")
    assert "1. Open /\n2. Click Buy" in text
    other = signup(env.client, "b@example.com")
    assert env.client.get(f"/runs/{rid}/report.md", headers=other).status_code == 404
