"""Phase 3 definition of done, against the real docker-compose stack.

    docker compose -f infra/docker-compose.yml up -d        (2 workers by default)
    python infra/smoke_test.py

1. Two scans run at the same time on two different workers.
2. Killing a worker mid-run marks its run failed cleanly (no run stuck in "running"),
   and the run can be retried on the remaining worker.

Uses the free no-LLM "crawler" model against BugShop, so it costs nothing.
"""

from __future__ import annotations

import subprocess
import sys
import time
import uuid

import httpx

API = "http://localhost:8100"
TARGET = "http://bugshop:3000"  # BugShop as seen from inside the stack
COMPOSE = ["docker", "compose", "-f", "infra/docker-compose.yml"]


def ok(msg: str) -> None:
    print(f"PASS  {msg}")


def fail(msg: str) -> None:
    print(f"FAIL  {msg}")
    sys.exit(1)


def wait(client: httpx.Client, run_id: str, until, timeout_s: float, every_s: float = 1.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        run = client.get(f"/runs/{run_id}").raise_for_status().json()
        if until(run):
            return run
        time.sleep(every_s)
    fail(f"run {run_id} did not reach the expected state in {timeout_s:.0f}s (last: {run['status']})")


def container_for(worker_id: str) -> str:
    """worker_id is '<hostname>:<pid>'; a container's hostname is its short id."""
    host = worker_id.split(":")[0]
    out = subprocess.run(["docker", "ps", "--format", "{{.ID}} {{.Names}}"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        cid, name = line.split()
        if cid.startswith(host) or host.startswith(cid):
            return name
    fail(f"no container for worker {worker_id}")


def main() -> None:
    client = httpx.Client(base_url=API, timeout=30)
    client.get("/health").raise_for_status()
    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    token = client.post("/auth/register", json={"email": email, "name": "Smoke", "password": "password123"}).json()
    client.headers["Authorization"] = f"Bearer {token['access_token']}"
    project = client.post("/projects", json={"name": "BugShop", "base_url": TARGET}).raise_for_status().json()

    # 1. Two scans at the same time on two workers -------------------------------------------
    def start(max_steps: int) -> str:
        r = client.post(f"/projects/{project['id']}/runs", json={"model": "crawler", "max_steps": max_steps})
        return r.raise_for_status().json()["id"]

    a, b = start(12), start(12)
    both_running = time.monotonic() + 60
    seen_together = False
    while time.monotonic() < both_running:
        runs = [client.get(f"/runs/{r}").json() for r in (a, b)]
        if all(r["status"] == "running" for r in runs):
            seen_together = True
            break
        if any(r["status"] in ("done", "failed", "stopped") for r in runs):
            break
        time.sleep(0.5)
    ra = wait(client, a, lambda r: r["status"] in ("done", "failed", "stopped"), 300)
    rb = wait(client, b, lambda r: r["status"] in ("done", "failed", "stopped"), 300)
    if ra["status"] != "done" or rb["status"] != "done":
        fail(f"scans did not finish cleanly: {ra['status']} ({ra['error']}), {rb['status']} ({rb['error']})")
    if min(ra["steps_taken"], rb["steps_taken"]) < 3:
        fail(f"a scan barely explored ({ra['steps_taken']} and {rb['steps_taken']} steps)")
    if ra["worker_id"].split(":")[0] == rb["worker_id"].split(":")[0]:
        fail(f"both scans ran on the same worker container ({ra['worker_id']})")
    overlap = min(ra["finished_at"], rb["finished_at"]) > max(ra["started_at"], rb["started_at"])
    if not (seen_together or overlap):
        fail("the two scans did not overlap in time")
    ok(
        f"two scans ran at the same time on two workers ({ra['worker_id']} and {rb['worker_id']}); "
        f"{ra['steps_taken']} and {rb['steps_taken']} steps, {ra['findings_count']} and {rb['findings_count']} findings"
    )
    steps = client.get(f"/runs/{a}/steps").json()
    shot = next(s["screenshot_key"] for s in steps if s["screenshot_key"])
    if client.get("/artifacts", params={"key": shot}).status_code != 200:
        fail("screenshot artifact not reachable")
    ok(f"steps and screenshots stored ({len(steps)} steps; e.g. {shot})")

    # 2. Kill a worker mid-run -----------------------------------------------------------------
    victim = start(60)
    running = wait(client, victim, lambda r: r["status"] == "running" and r["steps_taken"] >= 2, 120, 0.5)
    container = container_for(running["worker_id"])
    subprocess.run(["docker", "kill", container], check=True, capture_output=True)
    print(f"      killed {container} while it was on step {running['steps_taken']}")
    t0 = time.monotonic()
    dead = wait(client, victim, lambda r: r["status"] != "running", 120, 2)
    if dead["status"] != "failed" or dead["stop_reason"] != "worker_lost":
        fail(f"killed run ended as {dead['status']} / {dead['stop_reason']}")
    ok(f"killed run marked failed after {time.monotonic() - t0:.0f}s: {dead['error']}")
    stuck = [r for r in client.get(f"/projects/{project['id']}/runs").json() if r["status"] == "running"]
    if stuck:
        fail(f"runs still stuck in running: {[r['id'] for r in stuck]}")
    ok("no run left stuck in 'running'")

    retry = client.post(f"/runs/{victim}/retry").raise_for_status().json()
    retry_done = wait(client, retry["id"], lambda r: r["status"] in ("done", "failed", "stopped"), 600)
    if retry_done["status"] != "done":
        fail(f"retry ended {retry_done['status']}: {retry_done['error']}")
    ok(f"retry ran to completion on the surviving worker ({retry_done['worker_id']})")

    subprocess.run([*COMPOSE, "up", "-d", "--no-recreate", "worker"], check=False, capture_output=True)
    print("\nPhase 3 definition of done: MET")


if __name__ == "__main__":
    main()
