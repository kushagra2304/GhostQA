"""The run report as Markdown (download / paste into an issue tracker)."""

from __future__ import annotations

from collections import Counter

from ghostqa_api.models import Finding, Project, Run

SEVERITIES = ("critical", "high", "medium", "low")


def _minutes(run: Run) -> str:
    if run.started_at and run.finished_at:
        return f"{(run.finished_at - run.started_at).total_seconds() / 60:.1f} min"
    return "-"


def report_markdown(run: Run, project: Project, findings: list[Finding]) -> str:
    open_findings = [f for f in findings if f.status != "dismissed"]
    counts = Counter(f.severity for f in open_findings)
    by_severity = ", ".join(f"{counts[s]} {s}" for s in SEVERITIES if counts[s]) or "none"
    out = [
        f"# GhostQA report: {project.name}",
        "",
        f"- **Site:** {project.base_url}",
        f"- **Scan:** `{run.id}` ({run.mode.upper()} mode, model `{run.model}`)",
        f"- **Status:** {run.status}" + (f" ({run.stop_reason})" if run.stop_reason else ""),
        f"- **Coverage:** {run.pages_visited} pages, {run.steps_taken} steps, {_minutes(run)}",
        f"- **Cost:** ${run.llm_cost_usd:.4f}",
        f"- **Findings:** {len(open_findings)} open ({by_severity})"
        + (f", {len(findings) - len(open_findings)} dismissed" if len(findings) != len(open_findings) else ""),
        "",
    ]
    order = {s: i for i, s in enumerate(SEVERITIES)}
    for f in sorted(findings, key=lambda f: (f.status == "dismissed", order.get(f.severity, 9), f.ref)):
        tag = " (dismissed)" if f.status == "dismissed" else ""
        out += [f"## {f.ref} [{f.severity}] {f.title}{tag}", "", f"- **Type:** `{f.type}`  **Page:** `{f.page}`"]
        if f.github_issue_url:
            out.append(f"- **Issue:** {f.github_issue_url}")
        out += ["", f.description, "", "**Steps to reproduce**", ""]
        out += [f"{i}. {step}" for i, step in enumerate(f.repro_steps, start=1)]
        out += ["", f"**How to fix:** {f.fix_suggestion}", ""]
    if not findings:
        out.append("No problems found.")
    return "\n".join(out) + "\n"
