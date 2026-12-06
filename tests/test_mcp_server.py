"""Phase 8: the MCP server, called through a real MCP client against the API (in-process)."""

import asyncio
import uuid

import pytest
from conftest import make_project, signup
from mcp.client.client import Client

from ghostqa_api.models import Finding, Run
from mcp_server import server


@pytest.fixture
def mcp_env(env):
    signup(env.client, "me@example.com")
    server.set_client(server.GhostQA(env.client, email="me@example.com", password="password123"))
    yield env
    server.set_client(None)


def call(name: str, **args) -> tuple[str, bool]:
    async def go():
        async with Client(server.mcp) as c:
            r = await c.call_tool(name, args)
            return "\n".join(b.text for b in r.content if hasattr(b, "text")), bool(r.is_error)

    return asyncio.run(go())


def _auth(env):
    r = env.client.post("/auth/login", json={"email": "me@example.com", "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _seed_run(env, project_id) -> tuple[str, str]:
    with env.sessions() as db:
        run = Run(project_id=uuid.UUID(project_id), model="crawler", status="done", findings_count=2)
        db.add(run)
        db.flush()
        idor = Finding(
            run_id=run.id,
            ref="F-002",
            type="idor",
            category="security",
            severity="critical",
            title="Other users' orders are readable",
            description="Bob can read Alice's order.",
            page="http://localhost:3000/orders",
            details={
                "why": "Anyone with an account can read every order.",
                "message": "GET /api/orders/1001 as bob -> 200",
                "fixes": {"express": "if (order.userId !== req.user.id) return res.sendStatus(404)"},
            },
            repro_steps=["Log in as alice", "Open /api/orders/1001 as bob"],
        )
        link = Finding(
            run_id=run.id,
            ref="F-001",
            type="broken_link",
            category="bug",
            severity="medium",
            title="Broken link",
            description="404",
            page="http://localhost:3000/",
            fix_suggestion="Fix the link.",
            status="dismissed",
        )
        db.add_all([idor, link])
        db.commit()
        return str(run.id), str(idor.id)


def test_tools_are_listed_with_read_only_hints():
    async def go():
        async with Client(server.mcp) as c:
            return {t.name: t for t in (await c.list_tools()).tools}

    tools = asyncio.run(go())
    assert {"list_projects", "list_runs", "get_findings", "explain_finding", "start_scan", "scan_status"} <= set(tools)
    assert tools["get_findings"].annotations.read_only_hint is True
    assert tools["start_scan"].annotations.read_only_hint is False


def test_list_runs_findings_and_explain(mcp_env):
    p = make_project(mcp_env.client, _auth(mcp_env), url="http://localhost:3000")
    run_id, idor_id = _seed_run(mcp_env, p["id"])

    text, err = call("list_runs")
    assert not err and run_id in text and "Shop (http://localhost:3000)" in text and "2 findings" in text

    text, err = call("get_findings", run_id=run_id)
    assert not err and "F-002 [critical] Other users' orders are readable" in text
    assert "Broken link" not in text  # dismissed
    assert "Broken link" in call("get_findings", run_id=run_id, include_dismissed=True)[0]

    text, err = call("explain_finding", finding_id=idor_id, run_id=run_id)
    assert not err
    for part in (
        "## Why it matters",
        "GET /api/orders/1001 as bob",
        "1. Log in as alice",
        "### Express",
        "sendStatus(404)",
    ):
        assert part in text
    assert call("explain_finding", finding_id="f-002", run_id=run_id)[0] == text  # by ref too


def test_start_scan_on_a_local_target(mcp_env):
    make_project(mcp_env.client, _auth(mcp_env), url="http://localhost:3000")
    text, err = call("start_scan", project="shop", model="crawler", max_steps=20)
    assert not err and "Started QA scan" in text and "http://localhost:3200/runs/" in text
    assert len(mcp_env.queue.jobs) == 1
    run_id = text.split("scan ")[1].split(" ")[0]
    status, _ = call("scan_status", run_id=run_id)
    assert "queued" in status


def test_start_scan_refuses_unverified_sites_even_in_qa_mode(mcp_env):
    make_project(mcp_env.client, _auth(mcp_env), url="https://someone-else.example.com")
    text, err = call("start_scan", project="https://someone-else.example.com")
    assert err and "not verified" in text
    assert len(mcp_env.queue.jobs) == 0


def test_security_scan_needs_the_users_confirmation(mcp_env):
    make_project(mcp_env.client, _auth(mcp_env), url="http://localhost:3000")
    text, err = call("start_scan", project="Shop", mode="security")
    assert err and "own this site" in text and len(mcp_env.queue.jobs) == 0
    text, err = call("start_scan", project="Shop", mode="security", i_own_this_site=True, model="crawler")
    assert not err and "Started SECURITY scan" in text


def test_only_your_own_projects_are_visible(mcp_env):
    other = signup(mcp_env.client, "other@example.com")
    make_project(mcp_env.client, other, url="http://localhost:4000")
    text, err = call("start_scan", project="http://localhost:4000")
    assert err and 'No project "http://localhost:4000"' in text
    assert call("list_projects")[0].startswith("No projects yet")


def test_bad_password_is_reported_clearly(env):
    server.set_client(server.GhostQA(env.client, email="nobody@example.com", password="wrong-password"))
    try:
        text, err = call("list_projects")
        assert err and "rejected the email or password" in text
    finally:
        server.set_client(None)
