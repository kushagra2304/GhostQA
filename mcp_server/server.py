"""GhostQA as an MCP server: let Claude (or any MCP client) read your scans and start new ones.

    GHOSTQA_API_URL=http://localhost:8100 GHOSTQA_EMAIL=you@example.com GHOSTQA_PASSWORD=... \\
        python -m mcp_server.server              # stdio, for Claude Code / Claude Desktop

Tools: list_projects, list_runs, get_findings, explain_finding, start_scan, scan_status.

It is a thin client of the GhostQA API and signs in as you, so it can only see your
own projects. start_scan follows the same rules as the dashboard, and is stricter:
it only scans localhost / private-network targets or domains you have verified,
even in QA mode, because an AI assistant should never be talked into pointing
GhostQA at someone else's site.
"""

from __future__ import annotations

import os
from typing import Any, Literal

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
STACKS = {"nextjs": "Next.js", "express": "Express", "django_fastapi": "Django / FastAPI", "nginx": "Nginx"}
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


class GhostQAError(ToolError):
    """A problem the assistant should tell the user about (shown as the tool's error text)."""


class GhostQA:
    """Minimal GhostQA API client."""

    def __init__(
        self, http: httpx.Client, token: str | None = None, email: str | None = None, password: str | None = None
    ):
        self.http, self.token, self.email, self.password = http, token, email, password

    @classmethod
    def from_env(cls) -> GhostQA:
        url = os.environ.get("GHOSTQA_API_URL", "http://localhost:8100").rstrip("/")
        return cls(
            httpx.Client(base_url=url, timeout=30),
            token=os.environ.get("GHOSTQA_TOKEN"),
            email=os.environ.get("GHOSTQA_EMAIL"),
            password=os.environ.get("GHOSTQA_PASSWORD"),
        )

    def _login(self) -> None:
        if not (self.email and self.password):
            raise GhostQAError("Set GHOSTQA_TOKEN, or GHOSTQA_EMAIL and GHOSTQA_PASSWORD, for the GhostQA MCP server.")
        r = self.http.post("/auth/login", json={"email": self.email, "password": self.password})
        if r.status_code != 200:
            raise GhostQAError("GhostQA rejected the email or password.")
        self.token = r.json()["access_token"]

    def request(self, method: str, path: str, **kw) -> Any:
        if not self.token:
            self._login()
        try:
            r = self.http.request(method, path, headers={"Authorization": f"Bearer {self.token}"}, **kw)
            if r.status_code == 401 and self.email:  # token expired: sign in again once
                self._login()
                r = self.http.request(method, path, headers={"Authorization": f"Bearer {self.token}"}, **kw)
        except httpx.HTTPError as e:
            raise GhostQAError(f"Cannot reach the GhostQA API at {self.http.base_url}: {type(e).__name__}") from None
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = None
            raise GhostQAError(detail if isinstance(detail, str) else f"GhostQA API error {r.status_code}")
        return r.json() if r.content else None

    def get(self, path: str, **kw) -> Any:
        return self.request("GET", path, **kw)

    def project(self, ref: str) -> dict:
        """A project by id, name or URL."""
        projects = self.get("/projects")
        want = ref.strip().lower().rstrip("/")
        for p in projects:
            if want in (p["id"], p["name"].lower(), p["base_url"].lower()):
                return p
        names = ", ".join(f'"{p["name"]}"' for p in projects) or "none yet"
        raise GhostQAError(f'No project "{ref}". Your projects: {names}.')


# --- formatting ----------------------------------------------------------------------------


def _run_line(run: dict, project: dict | None = None) -> str:
    where = f"{project['name']} ({project['base_url']}) · " if project else ""
    stop = f" ({run['stop_reason']})" if run.get("stop_reason") else ""
    return (
        f"- run {run['id']} · {where}{run['mode'].upper()} · {run['status']}{stop} · "
        f"{run['findings_count']} findings · {run['steps_taken']} steps · {run['pages_visited']} pages · "
        f"${run['llm_cost_usd']:.4f} · started {run['created_at']}"
    )


def explain(f: dict, dashboard_url: str) -> str:
    out = [
        f"# {f['ref']} [{f['severity']}] {f['title']}",
        "",
        f"- Type: `{f['type']}` ({f['category']})",
        f"- Page: {f['page']}",
        f"- Status: {f['status']}" + (f" (issue: {f['github_issue_url']})" if f.get("github_issue_url") else ""),
        f"- Open in GhostQA: {dashboard_url}/runs/{f['run_id']}/findings/{f['id']}",
        "",
        "## What happened",
        "",
        f["description"],
    ]
    d = f.get("details") or {}
    if isinstance(d.get("why"), str) and d["why"]:
        out += ["", "## Why it matters", "", d["why"]]
    if f["category"] == "security" and isinstance(d.get("message"), str):
        out += ["", "## Evidence", "", "```", d["message"][:3000], "```"]
    if f.get("repro_steps"):
        out += ["", "## Steps to reproduce", ""] + [f"{i}. {s}" for i, s in enumerate(f["repro_steps"], start=1)]
    out += ["", "## How to fix", ""]
    fixes = d.get("fixes")
    if isinstance(fixes, dict) and fixes:
        for stack, text in fixes.items():
            out += [f"### {STACKS.get(stack, stack)}", "", "```", str(text).strip(), "```", ""]
    else:
        out.append(f.get("fix_suggestion") or "-")
    keys = ("request", "status", "href", "src", "element", "selector", "url")
    tech = {k: v for k, v in d.items() if k in keys and v not in (None, "")}
    if tech:
        out += ["", "## Technical details", ""] + [f"- {k}: {v}" for k, v in tech.items()]
    return "\n".join(out).strip() + "\n"


# --- the server ----------------------------------------------------------------------------

_client: GhostQA | None = None


def client() -> GhostQA:
    global _client
    if _client is None:
        _client = GhostQA.from_env()
    return _client


def set_client(c: GhostQA | None) -> None:
    """For tests."""
    global _client
    _client = c


def dashboard_url() -> str:
    return os.environ.get("GHOSTQA_DASHBOARD_URL", "http://localhost:3200").rstrip("/")


mcp = MCPServer(
    "ghostqa",
    instructions=(
        "GhostQA tests web apps like a real user and reports bugs and security problems. "
        "Use list_runs / get_findings / explain_finding to read results, and start_scan only when "
        "the user asks for a scan. Never set i_own_this_site=true unless the user has said, in this "
        "conversation, that they own the site or have written permission to test it."
    ),
)


@mcp.tool(annotations=READ_ONLY)
def list_projects() -> str:
    """List your GhostQA projects (the web apps you test), with whether security scans are allowed."""
    projects = client().get("/projects")
    if not projects:
        return "No projects yet. Create one in the GhostQA dashboard."
    return "\n".join(
        f"- {p['name']} · {p['base_url']} · id {p['id']} · "
        + ("security scans allowed" if p["security_allowed"] else "security scans need domain verification")
        for p in projects
    )


@mcp.tool(annotations=READ_ONLY)
def list_runs(project: str | None = None, limit: int = 10) -> str:
    """List recent scans, newest first.

    Args:
        project: a project id, name or URL. Leave empty for all projects.
        limit: how many scans to show (1-50).
    """
    c = client()
    limit = max(1, min(limit, 50))
    projects = [c.project(project)] if project else c.get("/projects")
    rows = [(run, p) for p in projects for run in c.get(f"/projects/{p['id']}/runs")]
    rows.sort(key=lambda rp: rp[0]["created_at"], reverse=True)
    if not rows:
        return "No scans yet."
    return "\n".join(_run_line(run, p) for run, p in rows[:limit])


@mcp.tool(annotations=READ_ONLY)
def scan_status(run_id: str) -> str:
    """The current status of one scan (use it to follow a scan you started)."""
    run = client().get(f"/runs/{run_id}")
    line = _run_line(run)
    if run.get("error"):
        line += f"\n  error: {run['error']}"
    for note in run.get("notes") or []:
        line += f"\n  note: {note}"
    return line + f"\n  live view: {dashboard_url()}/runs/{run_id}"


@mcp.tool(annotations=READ_ONLY)
def get_findings(
    run_id: str,
    severity: Literal["critical", "high", "medium", "low"] | None = None,
    include_dismissed: bool = False,
) -> str:
    """List the problems one scan found, most severe first. Use explain_finding for the full details of one.

    Args:
        run_id: the scan's id (from list_runs).
        severity: only this severity.
        include_dismissed: also list findings the user dismissed as not a problem.
    """
    params = {"severity": severity} if severity else {}
    findings = client().get(f"/runs/{run_id}/findings", params=params)
    if not include_dismissed:
        findings = [f for f in findings if f["status"] != "dismissed"]
    if not findings:
        return "No findings" + (f" with severity {severity}" if severity else "") + " in this scan."
    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f["severity"], 9), f["ref"]))
    return "\n".join(
        f"- {f['ref']} [{f['severity']}] {f['title']} · {f['type']} · {f['page']} · id {f['id']}"
        + (f" · {f['status']}" if f["status"] != "open" else "")
        for f in findings
    )


@mcp.tool(annotations=READ_ONLY)
def explain_finding(finding_id: str, run_id: str) -> str:
    """Everything about one finding: what happened, why it matters, evidence, steps to reproduce and how to fix it.

    Args:
        finding_id: the finding's id (from get_findings).
        run_id: the scan it belongs to.
    """
    for f in client().get(f"/runs/{run_id}/findings"):
        if f["id"] == finding_id or f["ref"].lower() == finding_id.lower():
            return explain(f, dashboard_url())
    raise GhostQAError(f"No finding {finding_id} in run {run_id}.")


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
def start_scan(
    project: str,
    mode: Literal["qa", "security"] = "qa",
    model: str | None = None,
    max_steps: int = 50,
    i_own_this_site: bool = False,
) -> str:
    """Start a scan of one of your projects. Only localhost / private-network sites and domains you have verified.

    Args:
        project: a project id, name or URL (from list_projects).
        mode: "qa" finds bugs; "security" also checks for security problems (needs two test accounts for
            the access-control check).
        model: an OpenRouter model id, or "crawler" (free, no AI). Empty: the server's default.
        max_steps: step budget (1-200).
        i_own_this_site: required for security mode. Only true if the user said in this conversation that
            they own the site or have written permission to test it.
    """
    c = client()
    p = c.project(project)
    if not p["security_allowed"]:
        raise GhostQAError(
            f"{p['base_url']} is not verified. From an assistant, GhostQA only scans localhost, private-network "
            "sites and domains whose ownership was proven in the dashboard (DNS TXT record or .well-known file)."
        )
    if mode == "security" and not i_own_this_site:
        raise GhostQAError(
            "Security scans need the user's confirmation that they own this site or have written permission to "
            "test it. Ask them, then call again with i_own_this_site=true."
        )
    body = {
        "mode": mode,
        "accept_terms": mode == "security" and i_own_this_site,
        "max_steps": max(1, min(max_steps, 200)),
    }
    if model:
        body["model"] = model
    run = c.request("POST", f"/projects/{p['id']}/runs", json=body)
    return (
        f"Started {mode.upper()} scan {run['id']} of {p['base_url']} with {run['model']} (up to {run['max_steps']} "
        f"steps). Watch it live: {dashboard_url()}/runs/{run['id']}. Use scan_status to follow it."
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
