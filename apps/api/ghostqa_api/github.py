"""GitHub issues from findings.

Two ways to file one, both from the finding page:

1. No token: a link to GitHub's "new issue" page with the title and body filled in.
   The user reviews it and clicks "Submit" on GitHub. Nothing is stored.
2. A token (fine-grained, "Issues: read and write" on one repository): GhostQA creates
   the issue itself and links it to the finding. The token is stored encrypted, like
   test-account passwords, and is never returned by the API.

Security findings are never filed automatically in a public repository: an issue
there would tell everyone how to attack the site. GitHub's private security
advisories are the right place for those.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, urlencode

import httpx

from ghostqa_api.cleanup import keep_files_days
from ghostqa_api.config import get_settings
from ghostqa_api.files import signed_url
from ghostqa_api.models import Finding

API = "https://api.github.com"
REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
ISSUE_SCREENSHOT_DAYS = 30  # screenshot links in an issue last this long, or until the file is deleted
PREFILL_MAX_BODY = 6000  # GitHub's new-issue URL stops working around 8 KB
DETAIL_KEYS = ("request", "status", "href", "src", "element", "selector", "duration_ms", "url")
STACK_NAMES = {"nextjs": "Next.js", "express": "Express", "django_fastapi": "Django / FastAPI", "nginx": "Nginx"}


class GitHubError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass
class RepoInfo:
    full_name: str
    private: bool
    has_issues: bool
    html_url: str


def parse_repo(value: str) -> str:
    """`owner/name`, also accepting a pasted github.com URL."""
    v = value.strip().removesuffix(".git").rstrip("/")
    v = re.sub(r"^(https?://)?(www\.)?github\.com/", "", v)
    if not REPO_RE.match(v):
        raise ValueError('use the form "owner/repository", e.g. "acme/shop"')
    return v


def github_client() -> httpx.Client:
    """Overridden in tests."""
    return httpx.Client(base_url=API, timeout=15)


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "GhostQA",
    }


def _error(r: httpx.Response, repo: str) -> GitHubError:
    if r.status_code == 401:
        return GitHubError(400, "GitHub rejected the token (expired or mistyped).")
    if r.status_code in (403, 404):
        return GitHubError(
            400,
            f"The token cannot reach {repo}. Give it access to this repository with "
            '"Issues: read and write" permission.',
        )
    if r.status_code == 410:
        return GitHubError(400, f"Issues are turned off for {repo}.")
    return GitHubError(502, f"GitHub answered {r.status_code}.")


def repo_info(client: httpx.Client, repo: str, token: str) -> RepoInfo:
    r = client.get(f"/repos/{repo}", headers=_headers(token))
    if r.status_code != 200:
        raise _error(r, repo)
    data = r.json()
    return RepoInfo(data["full_name"], bool(data.get("private")), bool(data.get("has_issues", True)), data["html_url"])


def create_issue(client: httpx.Client, repo: str, token: str, title: str, body: str) -> str:
    r = client.post(f"/repos/{repo}/issues", headers=_headers(token), json={"title": title, "body": body})
    if r.status_code != 201:
        raise _error(r, repo)
    return r.json()["html_url"]


# --- the issue text ----------------------------------------------------------------------


def issue_title(f: Finding) -> str:
    prefix = "[Security] " if f.category == "security" else ""
    return f"{prefix}{f.title}"[:250]


def _absolute(path: str | None, base: str) -> str | None:
    return f"{base.rstrip('/')}{path}" if path else None


def _screenshot_expiry(run) -> datetime:
    """When the screenshot link in an issue stops working."""
    expires = datetime.now(UTC) + timedelta(days=ISSUE_SCREENSHOT_DAYS)
    keep = keep_files_days()
    if keep and run.finished_at:
        finished = run.finished_at if run.finished_at.tzinfo else run.finished_at.replace(tzinfo=UTC)
        expires = min(expires, finished + timedelta(days=keep))
    return expires


def issue_body(f: Finding, *, short: bool = False) -> str:
    """Markdown for the issue. `short` keeps it small enough for a prefilled link."""
    s = get_settings()
    run = f.run
    finding_url = f"{s.dashboard_url}/runs/{run.id}/findings/{f.id}"
    expires = _screenshot_expiry(run)
    ttl_s = int((expires - datetime.now(UTC)).total_seconds())
    shot_path = signed_url(f.evidence_files[0], ttl_s) if f.evidence_files and ttl_s > 0 else None
    shot = _absolute(shot_path, s.public_api_url)
    found = run.finished_at or run.created_at
    out = [
        f"**Severity:** {f.severity} · **Type:** `{f.type}` · **Page:** {f.page}",
        "",
        f.description,
        "",
    ]
    why = f.details.get("why")
    if isinstance(why, str) and why:
        out += [f"**Why it matters:** {why}", ""]
    evidence = f.details.get("message")
    if f.category == "security" and isinstance(evidence, str) and evidence:
        out += ["### Evidence", "", "```", evidence[:1500], "```", ""]
    if f.repro_steps:
        out += ["### Steps to reproduce", ""]
        out += [f"{i}. {step}" for i, step in enumerate(f.repro_steps, start=1)]
        out.append("")
    if shot:
        out += ["### Screenshot", "", f"![Screenshot at the moment GhostQA found it]({shot})", ""]
        out += [f"<sub>The screenshot link stops working on {expires:%Y-%m-%d}.</sub>", ""]
    out += ["### How to fix", ""]
    fixes = f.details.get("fixes")
    if isinstance(fixes, dict) and fixes:
        stacks = list(fixes.items())[:1] if short else list(fixes.items())
        for stack, text in stacks:
            out += [f"**{STACK_NAMES.get(stack, stack)}**", "", "```", str(text).strip(), "```", ""]
        if short and len(fixes) > 1:
            out += [f"Fixes for other stacks: [GhostQA]({finding_url})", ""]
    else:
        out += [f.fix_suggestion or "-", ""]
    details = {k: f.details[k] for k in DETAIL_KEYS if f.details.get(k) not in (None, "")}
    if details and not short:
        out += [
            "<details><summary>Technical details</summary>",
            "",
            "```json",
            json.dumps(details, indent=2, default=str)[:2000],
            "```",
            "",
            "</details>",
            "",
        ]
    out += [
        "---",
        f"Found by [GhostQA]({finding_url}) ({run.mode.upper()} scan `{str(run.id)[:8]}`, "
        f"finding {f.ref}, {found:%Y-%m-%d}).",
    ]
    return "\n".join(out)


def prefill_url(repo: str, f: Finding) -> str:
    body = issue_body(f)
    if len(body) > PREFILL_MAX_BODY:
        body = issue_body(f, short=True)
    if len(body) > PREFILL_MAX_BODY:
        body = body[: PREFILL_MAX_BODY - 40] + "\n\n…(shortened; full report in GhostQA)"
    return f"https://github.com/{quote(repo)}/issues/new?" + urlencode({"title": issue_title(f), "body": body})
