"""The AI benchmark (resuming, counting, publishing) and the replay publisher. No AI, no Docker."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))

import ai_benchmark as ab  # noqa: E402
import publish_replay  # noqa: E402

FREE = "nvidia/some-model:free"


def _row(bugs="all", found=8, model=FREE, steps=40, **extra):
    row = {
        "run_id": "r1", "bugs": bugs, "model": model, "max_steps": steps, "config": "lean", "steps": steps,
        "stop_reason": "max_steps", "llm_cost_usd": 0.0, "date": "2027-01-02",
    }  # fmt: skip
    if bugs == "all":
        ids = [f"BUG-{i:02}" for i in range(1, found + 1)]
        row |= {
            "planted": 20,
            "found": found,
            "found_bugs": {i: ["F-001"] for i in ids},
            "precision": 1.0,
            "unmatched_findings": [],
        }
    else:
        row |= {"false_alarms": 0}
    return row | extra


@pytest.fixture
def bench(monkeypatch, tmp_path):
    """main() with a fake quota, shop and agent. `bench.outcomes` says how each run ends."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("GHOSTQA_MODEL", FREE)
    evals = tmp_path / "evals.md"
    evals.write_text(f"# Evals\n\n{ab.START}\nnothing yet\n{ab.END}\n\nafter\n", encoding="utf-8")
    monkeypatch.setattr(ab, "RESULTS", tmp_path / "results.jsonl")
    state = type("B", (), {"quota": {"used": 0, "limit": 50, "remaining": 50}, "ran": [], "outcomes": []})
    state.evals, state.summary = evals, tmp_path / "ai.json"
    real_publish = ab.publish
    monkeypatch.setattr(ab, "publish", lambda done: real_publish(done, state.summary, evals))
    monkeypatch.setattr(ab, "free_quota", lambda *_: dict(state.quota))
    monkeypatch.setattr(ab, "start_shop", lambda mode, url: None)

    def run(url, mode, model, steps, config):
        state.ran.append((mode, steps))
        state.quota["remaining"] -= steps
        reason = state.outcomes.pop(0) if state.outcomes else "max_steps"
        return _row(mode, model=model, steps=steps, stop_reason=reason)

    monkeypatch.setattr(ab, "benchmark_run", run)
    return state


def test_small_free_quota_does_one_short_run_a_day_and_resumes(bench, capsys):
    for day in range(7):
        bench.quota["remaining"] = 50
        assert ab.main([]) == 0
        assert len(bench.ran) == day + 1  # the second run of the day would not fit
    assert [m for m, _ in bench.ran] == ab.PLAN and {s for _, s in bench.ran} == {40}
    bench.quota["remaining"] = 50
    ab.main([])
    assert len(bench.ran) == 7 and "plan is complete" in capsys.readouterr().out


def test_large_quota_does_everything_in_one_go_with_full_runs(bench):
    bench.quota = {"used": 0, "limit": 1000, "remaining": 1000}
    ab.main([])
    assert bench.ran == [(m, 100) for m in ab.PLAN]


def test_a_run_that_breaks_off_is_not_counted(bench):
    bench.outcomes = ["llm_rate_limited"]
    assert ab.main([]) == 1
    assert not ab.RESULTS.exists()


def test_nothing_is_published_before_there_are_enough_runs(bench):
    bench.quota = {"used": 0, "limit": 1000, "remaining": 350}  # three full runs: bugs, bugs, clean
    ab.main([])
    assert [m for m, _ in bench.ran] == ["all", "all", "none"] and not bench.summary.exists()
    bench.quota["remaining"] = 120
    ab.main([])
    assert json.loads(bench.summary.read_text())["bugRuns"] == 3
    text = bench.evals.read_text(encoding="utf-8")
    assert "mean 8 of 20" in text and "nothing yet" not in text
    assert text.startswith("# Evals") and text.endswith("after\n")


def test_status_runs_nothing(bench):
    assert ab.main(["--status"]) == 0 and bench.ran == []


def test_series_are_never_mixed():
    rows = [_row(), _row(steps=100), _row(model="other"), _row(config="baseline")]
    assert len(ab.series(rows, FREE, 40, "lean")) == 1


def test_summary_numbers():
    done = [_row(found=6), _row(found=10), _row("none", false_alarms=2), _row(found=9, precision=0.85)]
    s = ab.summarize(done)
    assert (s["foundMean"], s["foundMin"], s["foundMax"], s["foundInAnyRun"]) == (8.3, 6, 10, 10)
    assert s["precision"] == 0.95 and s["falseAlarms"] == 2
    assert ab.summarize(done[:3]) is None


def test_quota_day_ends_at_utc_midnight():
    now = datetime(2027, 1, 1, 9, 30, tzinfo=UTC)
    assert ab.resets_at(now) == f"{datetime(2027, 1, 2, tzinfo=UTC).astimezone():%A %H:%M}"


def test_evals_doc_has_the_markers():
    text = (ROOT / "docs" / "evals.md").read_text(encoding="utf-8")
    assert text.count(ab.START) == 1 and text.count(ab.END) == 1


# --- replay ---------------------------------------------------------------------------------------


def _run_dir(tmp_path, model=FREE):
    from PIL import Image

    run = tmp_path / "run"
    (run / "screenshots").mkdir(parents=True)
    actions = [
        ({"action": "click", "reason": "Open sign up."}, '[6] link "Sign up" -> /signup'),
        ({"action": "type", "text": "s3cret-pw", "reason": "r"}, '[9] textbox "Password (at least 8 characters)"'),
        ({"action": "scroll", "text": "down", "reason": "r"}, None),
    ]
    steps = []
    for i, (action, element) in enumerate(actions, start=1):
        shot = f"screenshots/step-{i:03}.jpg"
        Image.new("RGB", (1280, 800)).save(run / shot)
        steps.append(
            {"index": i, "url": "http://localhost:3000/signup", "action": action, "element": element,
             "outcome": "ok", "screenshot": shot}
        )  # fmt: skip
    data = {"model": model, "started_at": "2027-01-02T10:00:00+00:00", "steps": steps}
    (run / "run.json").write_text(json.dumps(data), encoding="utf-8")
    web = tmp_path / "web"
    (web / "lib").mkdir(parents=True)
    return run, web


def test_publish_replay(tmp_path):
    run, web = _run_dir(tmp_path)
    (web / "public" / "replay").mkdir(parents=True)
    (web / "public" / "replay" / "step-099.webp").write_bytes(b"old")
    publish_replay.main([str(run), "--steps", "2-3", "--web", str(web)])
    text = (web / "lib" / "replay.json").read_text(encoding="utf-8")
    data = json.loads(text)
    assert (data["firstStep"], data["lastStep"], data["totalSteps"]) == (2, 3, 3)
    assert data["steps"][0]["action"].startswith("Type the test password into") and "s3cret" not in text
    names = sorted(p.name for p in (web / "public" / "replay").iterdir())
    assert names == ["step-002.webp", "step-003.webp"]  # the previous replay is gone


@pytest.mark.parametrize(
    "element, name",
    [
        ('[4] link "Cart1" -> /cart', "Cart"),
        ('[11] link "Canvas Weekender Bag $64.00Sale" -> /products/2', "Canvas Weekender Bag"),
        ('[10] button "Sign up"', "Sign up"),
        (None, ""),
    ],
)
def test_labels_read_well(element, name):
    assert publish_replay.label({"element": element}) == name


def test_only_ai_runs_can_be_published(tmp_path):
    run, web = _run_dir(tmp_path, model="crawler")
    with pytest.raises(SystemExit, match="AI runs"):
        publish_replay.main([str(run), "--web", str(web)])


def test_published_replay_is_complete():
    data = json.loads((ROOT / "apps/web/lib/replay.json").read_text(encoding="utf-8"))
    for s in data["steps"]:
        assert (ROOT / f"apps/web/public/replay/step-{s['index']:03}.webp").exists()
