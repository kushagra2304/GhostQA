"""A readable findings report (findings.md next to run.json)."""

from __future__ import annotations

from collections import Counter

from worker.findings import Finding


def findings_markdown(findings: list[Finding]) -> str:
    if not findings:
        return "# GhostQA findings\n\nNo problems found.\n"
    counts = Counter(f.severity for f in findings)
    summary = ", ".join(f"{counts[s]} {s}" for s in ("critical", "high", "medium", "low") if counts[s])
    out = [f"# GhostQA findings\n\n{len(findings)} problem(s): {summary}.\n"]
    for f in findings:
        out.append(f"## {f.id} [{f.severity}] {f.title}\n")
        out.append(
            f"- **Detector:** `{f.detector}`  **Page:** `{f.page}`  **Seen:** {f.occurrences}x "
            f"(steps {', '.join(map(str, f.evidence_steps))})"
        )
        if f.screenshot:
            out.append(f"- **Screenshot:** [{f.screenshot}]({f.screenshot})")
        if f.video_offset_s is not None:
            out.append(f"- **Video:** around {f.video_offset_s:.0f}s into the run recording")
        if f.judged_by:
            out.append(f"- **Confirmed by:** {f.judged_by}")
        out.append(f"\n{f.description}\n")
        out.append("**Steps to reproduce**\n")
        out += [f"{i}. {s}" for i, s in enumerate(f.repro_steps, start=1)]
        out.append(f"\n**How to fix:** {f.fix_suggestion}\n")
    return "\n".join(out) + "\n"
