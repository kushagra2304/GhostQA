"""Old scan files are deleted; reports stay. Deleting a project deletes its files."""

import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import make_project, signup

from ghostqa_api.cleanup import Cleaner, delete_old_files, keep_files_days
from ghostqa_api.models import Finding, Run, Step
from ghostqa_api.runs import DONE, RUNNING, now


def _scan(env, auth, project_id, *, days_old: float, status=DONE) -> uuid.UUID:
    """A scan with one step, one finding and three files."""
    r = env.client.post(f"/projects/{project_id}/runs", json={"model": "crawler"}, headers=auth)
    rid = uuid.UUID(r.json()["id"])
    shot = f"runs/{rid}/screenshots/step-001.jpg"
    for key in (shot, f"runs/{rid}/video/run.webm", f"runs/{rid}/network.har"):
        env.storage.put_bytes(key, b"data")
        env.storage.written[key] = now() - timedelta(days=days_old)
    with env.sessions() as db:
        run = db.get(Run, rid)
        run.status, run.artifacts_prefix = status, f"runs/{rid}"
        run.finished_at = now() - timedelta(days=days_old) if status == DONE else None
        db.add(Step(run_id=rid, index=1, action="click", url="http://shop.test", screenshot_key=shot))
        db.add(
            Finding(
                run_id=rid,
                ref="F-001",
                type="broken_link",
                severity="low",
                title="Broken link",
                description="d",
                page="/",
                evidence_files=[shot],
            )
        )
        db.commit()
    return rid


@pytest.fixture
def project(env):
    auth = signup(env.client)
    return auth, make_project(env.client, auth)["id"]


def _clean(env, days=7):
    with env.sessions() as db:
        return delete_old_files(db, env.storage, days)


def test_old_files_go_and_the_report_stays(env, project):
    auth, pid = project
    old, recent = _scan(env, auth, pid, days_old=8), _scan(env, auth, pid, days_old=6)
    assert _clean(env) == 1
    assert env.storage.run_ids() == [str(recent)]

    run = env.client.get(f"/runs/{old}", headers=auth).json()
    assert run["status"] == DONE and run["files_deleted_at"]
    [finding] = env.client.get(f"/runs/{old}/findings", headers=auth).json()
    assert finding["title"] == "Broken link" and finding["evidence_urls"] == []  # no links to missing files
    [step] = env.client.get(f"/runs/{old}/steps", headers=auth).json()
    assert step["action"] == "click" and step["screenshot_url"] is None
    assert set(env.client.get(f"/runs/{old}/files", headers=auth).json().values()) == {None}
    assert env.client.get(f"/runs/{old}/report.md", headers=auth).status_code == 200

    kept = env.client.get(f"/runs/{recent}", headers=auth).json()
    assert kept["files_deleted_at"] is None
    assert env.client.get(f"/runs/{recent}/files", headers=auth).json()["video"]
    assert _clean(env) == 0  # nothing left to do


def test_a_running_scan_is_never_cleaned(env, project):
    auth, pid = project
    rid = _scan(env, auth, pid, days_old=30, status=RUNNING)
    assert _clean(env) == 0 and env.storage.run_ids() == [str(rid)]


def test_zero_days_keeps_everything(env, project):
    auth, pid = project
    _scan(env, auth, pid, days_old=400)
    assert _clean(env, days=0) == 0 and len(env.storage.objects) == 3


def test_storage_failure_is_retried_and_does_not_block_others(env, project, monkeypatch):
    auth, pid = project
    bad, good = _scan(env, auth, pid, days_old=9), _scan(env, auth, pid, days_old=9)
    real = env.storage.delete_prefix

    def flaky(prefix):
        if str(bad) in prefix:
            raise OSError("storage is down")
        return real(prefix)

    monkeypatch.setattr(env.storage, "delete_prefix", flaky)
    assert _clean(env) == 1
    assert env.client.get(f"/runs/{bad}", headers=auth).json()["files_deleted_at"] is None
    assert env.client.get(f"/runs/{good}", headers=auth).json()["files_deleted_at"]
    monkeypatch.setattr(env.storage, "delete_prefix", real)
    assert _clean(env) == 1 and env.storage.run_ids() == []


def test_leftovers_of_unknown_scans_go_once_they_are_old(env):
    for name, days in (("old", 8), ("new", 1)):
        key = f"runs/{name}/video/run.webm"
        env.storage.put_bytes(key, b"x")
        env.storage.written[key] = now() - timedelta(days=days)
    assert _clean(env) == 1 and env.storage.run_ids() == ["new"]


def test_deleting_a_project_deletes_only_its_files(env, project):
    auth, pid = project
    _scan(env, auth, pid, days_old=0)
    other = _scan(env, auth, make_project(env.client, auth)["id"], days_old=0)
    assert env.client.delete(f"/projects/{pid}", headers=auth).status_code == 204
    assert env.storage.run_ids() == [str(other)]


def test_project_is_deleted_even_if_storage_is_down(env, project, monkeypatch):
    auth, pid = project
    _scan(env, auth, pid, days_old=0)

    def down(prefix):
        raise OSError("storage is down")

    monkeypatch.setattr(env.storage, "delete_prefix", down)
    assert env.client.delete(f"/projects/{pid}", headers=auth).status_code == 204
    assert env.client.get(f"/projects/{pid}", headers=auth).status_code == 404


@pytest.mark.parametrize("value, is_hosted, days", [(None, "1", 7), (None, "0", 0), ("3", "0", 3), ("0", "1", 0)])
def test_how_long_files_are_kept(monkeypatch, value, is_hosted, days):
    monkeypatch.setenv("GHOSTQA_HOSTED", is_hosted)
    monkeypatch.delenv("GHOSTQA_KEEP_FILES_DAYS", raising=False)
    if value is not None:
        monkeypatch.setenv("GHOSTQA_KEEP_FILES_DAYS", value)
    assert keep_files_days() == days


def test_background_cleaner_survives_errors(env, project, monkeypatch):
    monkeypatch.setenv("GHOSTQA_KEEP_FILES_DAYS", "7")
    auth, pid = project
    _scan(env, auth, pid, days_old=8)
    calls = []

    def storage():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("storage is still starting")
        return env.storage

    cleaner = Cleaner(env.sessions, storage, every_s=0.02, first_after_s=0)
    cleaner.start()
    deadline = time.monotonic() + 5
    while env.storage.objects and time.monotonic() < deadline:
        time.sleep(0.02)
    cleaner.stop()
    assert env.storage.objects == {}


def test_issue_screenshot_link_does_not_outlive_the_file(env, project, monkeypatch):
    from ghostqa_api.github import issue_body

    auth, pid = project
    rid = _scan(env, auth, pid, days_old=2)
    with env.sessions() as db:
        finding = db.query(Finding).filter(Finding.run_id == rid).one()
        monkeypatch.setenv("GHOSTQA_KEEP_FILES_DAYS", "7")
        assert f"stops working on {datetime.now(UTC) + timedelta(days=5):%Y-%m-%d}" in issue_body(finding)
        monkeypatch.setenv("GHOSTQA_KEEP_FILES_DAYS", "0")
        assert f"stops working on {datetime.now(UTC) + timedelta(days=30):%Y-%m-%d}" in issue_body(finding)
        monkeypatch.setenv("GHOSTQA_KEEP_FILES_DAYS", "1")
        assert "Screenshot" not in issue_body(finding)
