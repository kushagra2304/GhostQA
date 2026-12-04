"""The BugShop answer key is the benchmark's ground truth, so keep it honest:
20 bugs, well-formed, covering every QA detector, and in sync with the app."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BUGSHOP = ROOT / "benchmarks" / "bugshop"
DETECTORS = {
    "console_error",
    "failed_request",
    "broken_link",
    "broken_image",
    "dead_button",
    "page_crash",
    "form_problem",
    "mobile_layout",
    "slow_page",
}
SEVERITIES = {"low", "medium", "high", "critical"}
REQUIRED = {"id", "key", "detector", "severity", "page", "trigger", "signal", "match"}


@pytest.fixture(scope="module")
def bugs() -> list[dict]:
    return yaml.safe_load((BUGSHOP / "answer_key.yaml").read_text(encoding="utf-8"))["bugs"]


def test_twenty_bugs_with_sequential_ids(bugs):
    assert [b["id"] for b in bugs] == [f"BUG-{i:02d}" for i in range(1, 21)]


def test_every_bug_is_well_formed(bugs):
    for bug in bugs:
        missing = REQUIRED - bug.keys()
        assert not missing, f"{bug['id']} is missing {missing}"
        assert bug["detector"] in DETECTORS, bug["id"]
        assert bug["severity"] in SEVERITIES, bug["id"]
        assert bug["match"], f"{bug['id']} needs match hints for scoring"


def test_keys_are_unique(bugs):
    keys = [b["key"] for b in bugs]
    assert len(keys) == len(set(keys))


def test_all_nine_detectors_are_covered(bugs):
    assert {b["detector"] for b in bugs} == DETECTORS


@pytest.fixture(scope="module")
def security_bugs() -> list[dict]:
    return yaml.safe_load((BUGSHOP / "answer_key.yaml").read_text(encoding="utf-8"))["security_bugs"]


def test_answer_key_matches_app_registry(bugs, security_bugs):
    source = (BUGSHOP / "lib" / "bugs.ts").read_text(encoding="utf-8")
    registry = dict(re.findall(r'\{ id: "((?:BUG|SEC)-\d\d)", key: "(\w+)" \}', source))
    assert registry == {b["id"]: b["key"] for b in bugs + security_bugs}


def test_security_bugs_are_well_formed(security_bugs):
    assert [b["id"] for b in security_bugs] == [f"SEC-{i:02d}" for i in range(1, 12)]
    for bug in security_bugs:
        assert {"id", "key", "check", "type", "severity", "signal", "match"} <= bug.keys(), bug["id"]
        assert bug["severity"] in SEVERITIES


def test_every_bug_has_a_verifier_check(bugs):
    source = (BUGSHOP / "verify_bugs.py").read_text(encoding="utf-8")
    checks = {f"BUG-{n}" for n in re.findall(r"^def bug(\d\d)\(", source, flags=re.M)}
    checks |= {f"SEC-{n}" for n in re.findall(r"^def sec(\d\d)\(", source, flags=re.M)}
    assert checks == {b["id"] for b in bugs} | {f"SEC-{i:02d}" for i in range(1, 12)}


def test_every_flag_is_used_in_the_app(bugs):
    """A flag that no code reads would be a bug that can never appear."""
    code = "\n".join(
        p.read_text(encoding="utf-8")
        for folder in ("app", "components", "lib")
        for p in (BUGSHOP / folder).rglob("*.ts*")
        if p.name not in {"bugs.ts", "bugs.test.ts"}
    )
    unused = [b["key"] for b in bugs if f'"{b["key"]}"' not in code]
    assert not unused, f"flags never read by the app: {unused}"
