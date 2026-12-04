"""`ghostqa` command line.

ghostqa explore http://localhost:3000 --max-steps 100
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse

import typer

from worker.config import REPO_ROOT, Budget, LLMSettings

app = typer.Typer(add_completion=False, help="GhostQA: an AI agent that tests web apps like a real user.")


@app.callback()
def _main() -> None:
    """GhostQA command line."""
    # Page text is full of characters (arrows, hearts, accents) that the default
    # Windows console encoding cannot print.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _line(log, step) -> None:
    from urllib.parse import urlparse as _p

    action = step.action
    what = action["action"]
    if step.element:
        what += " " + step.element.split(" -> ")[0][:60]
    elif action.get("url"):
        what += f" {action['url']}"
    elif action.get("text"):
        what += f" {action['text']}"
    flags = ""
    if step.repeat_blocked:
        flags += " [loop guard]"
    if step.events:
        flags += f" [{len(step.events)} page event(s)]"
    typer.echo(
        f"{step.index:>4}  {(_p(step.url).path or '/')[:22]:<22} {what[:70]:<70} -> {step.outcome[:40]}"
        f"  ${log.llm_cost_usd:.4f}{flags}"
    )
    typer.secho(f"        why: {action.get('reason', '')[:110]}", dim=True)
    for title in step.new_findings:
        typer.secho(f"        FOUND: {title}", fg="yellow")


@app.command()
def explore(
    url: str = typer.Argument(..., help="Start URL of the app to explore, e.g. http://localhost:3000"),
    max_steps: int = typer.Option(150, help="Stop after this many actions."),
    max_cost: float = typer.Option(0.50, help="Stop before LLM spend passes this many USD."),
    model: str = typer.Option(
        None, help="OpenRouter model id (default: GHOSTQA_MODEL or the free nvidia/nemotron-3.5-super-vl:free)."
    ),
    goal: str = typer.Option(None, help="What to focus on (default: explore the main flows)."),
    headed: bool = typer.Option(False, "--headed", help="Show the browser window."),
    out: Path = typer.Option(REPO_ROOT / "runs", help="Where run logs and screenshots go."),
    trace: bool = typer.Option(True, help="Record the run with Agent Doctor."),
    detect: bool = typer.Option(True, help="Run the bug detectors and write findings."),
    judge: bool = typer.Option(True, help="Let the LLM judge ambiguous form errors (a few extra calls)."),
    record: bool = typer.Option(True, help="Save a video and a network log (HAR) of the run."),
    config: str = typer.Option(None, help="Agent config preset: lean (default), baseline, small_screenshot, ..."),
    security: bool = typer.Option(
        False,
        "--security",
        help="Also run security checks. Local targets only; verify public sites in the app.",
    ),
    account: list[str] = typer.Option(
        None,
        "--account",
        help="Test account as EMAIL:PASSWORD. Give two (user A, then user B) for the access-control "
        "and login rate-limit checks in --security mode.",
    ),
    login_path: str = typer.Option(None, help="Login page path, if GhostQA cannot find it (e.g. /#/login)."),
) -> None:
    """Explore a web app on its own, detect bugs, and save findings with evidence."""
    from worker import tracing
    from worker.agent.config import DEFAULT_CONFIG, preset
    from worker.agent.llm import LLMFormJudge, OpenRouterDecider
    from worker.agent.loop import DEFAULT_GOAL, Explorer
    from worker.agent.loop import explore as traced_explore
    from worker.agent.runlog import new_run_id
    from worker.browser.session import BrowserSession
    from worker.security import Account

    if urlparse(url).scheme not in ("http", "https"):
        raise typer.BadParameter("URL must start with http:// or https://")
    if not trace:
        tracing.disable()
    if security:
        from worker.security.targets import is_local_target

        if not is_local_target(url):
            typer.secho(
                "Security checks only run on sites you have proven you own. From the command line that means "
                "localhost or a private network address; for a public site, verify the domain in the GhostQA app.",
                fg="red",
            )
            raise typer.Exit(2)

    accounts = []
    for i, raw in enumerate(account or []):
        user, sep, password = raw.partition(":")
        if not sep or not user or not password:
            raise typer.BadParameter("--account must look like EMAIL:PASSWORD")
        accounts.append(Account(label=f"user {'AB'[i] if i < 2 else i + 1}", username=user, password=password))

    try:
        decider = OpenRouterDecider(LLMSettings.from_env(model))
    except RuntimeError as e:
        typer.secho(str(e), fg="red")
        raise typer.Exit(2) from None

    budget = Budget(max_steps=max_steps, max_cost_usd=max_cost)
    typer.secho(
        f"GhostQA exploring {url}  (model {decider.model}, max {max_steps} steps, max ${max_cost:.2f})", bold=True
    )
    run_id = new_run_id(url)
    with BrowserSession(url, headless=not headed, record_dir=out / run_id if record else None) as session:
        explorer = Explorer(
            session,
            decider,
            budget,
            out,
            goal=goal or DEFAULT_GOAL,
            on_step=_line,
            run_id=run_id,
            detect=detect,
            judge=LLMFormJudge(decider) if (detect and judge) else None,
            config=preset(config or DEFAULT_CONFIG),
            security=security,
            accounts=accounts,
            login_path=login_path,
        )
        typer.echo(f"Test data: {explorer.data.email} / {explorer.data.password}\n")
        log = traced_explore(url, explorer)

    typer.echo("")
    typer.secho(f"Run {log.status}: {log.stop_reason}" + (f" ({log.error})" if log.error else ""), bold=True)
    typer.echo(
        f"  steps: {len(log.steps)}   LLM cost: ${log.llm_cost_usd:.4f}   pages: {len(log.pages_visited)}   "
        f"screens: {log.distinct_states}"
    )
    typer.echo(f"  flows completed (agent's view): {', '.join(log.flows_completed) or 'none'}")
    typer.echo(
        f"  loop guard: {log.repeats_blocked} repeat(s) blocked, "
        f"most times one action ran on one screen: {log.max_repeats_on_one_state}"
    )
    if detect:
        by = ", ".join(f"{n} {d}" for d, n in sorted(log.findings_by_detector.items())) or "none"
        typer.secho(f"  findings: {log.findings_count} ({by})", bold=True)
        typer.echo(f"  report: {log.dir / 'findings.md'}")
        for note in log.security_notes:
            typer.secho(f"  security note: {note}", fg="yellow")
    typer.echo(f"  log: {log.dir / 'run.json'}")
    if tracing.ENABLED and trace:
        typer.echo("  trace: agent-doctor show last   |   agent-doctor analyze last")
    if log.status == "failed":
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
