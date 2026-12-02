"""Detector 7: forms that accept invalid data or reject valid data.

Two checks, both from facts in the browser:
- Invalid data accepted: the agent typed a clearly invalid value (an email without
  "@", a negative number) and the app saved it anyway (a POST/PUT/PATCH came back 2xx
  with no error message on screen).
- Valid data rejected: the agent submitted only good test data and got an error
  message back. Some of those are correct ("an account with this email already
  exists"), so an LLM judge decides; without a judge, only messages that call a
  well-formed value invalid are reported.
"""

from __future__ import annotations

import re
from typing import Protocol

from worker.detectors.base import Detector, StepContext, TypedValue, path_of
from worker.findings import Finding

ERROR_WORDS = re.compile(
    r"invalid|not valid|valid (email|address|number)|error|wrong|failed|went wrong|"
    r"must be|required|please enter|cannot|can't|unable",
    re.I,
)
SUBMIT_WORDS = re.compile(
    r"submit|save|sign|log ?in|register|subscribe|apply|place|continue|send|update|"
    r"create|search|checkout|confirm|add",
    re.I,
)
MUTATION = re.compile(r"^(POST|PUT|PATCH|DELETE) (\S+) -> (\d{3})$")


class FormJudge(Protocol):
    model: str

    def is_wrongly_rejected(
        self, page: str, fields: list[TypedValue], button: str, messages: list[str]
    ) -> tuple[bool, str]: ...


def _mutations(requests: list[str]) -> list[tuple[str, str, int]]:
    out = []
    for r in requests:
        m = MUTATION.match(r)
        if m:
            out.append((m.group(1), m.group(2), int(m.group(3))))
    return out


class FormProblems(Detector):
    name = "form_problem"

    def __init__(self, judge: FormJudge | None = None):
        self.judge = judge

    def on_step(self, ctx: StepContext) -> list[Finding]:
        out = ctx.outcome
        page = path_of(ctx.before.url)
        mutations = _mutations(out.requests)
        saved = [m for m in mutations if 200 <= m[2] < 300]
        errors = [m for m in out.messages_after if ERROR_WORDS.search(m)]
        findings = []

        invalid = [t for t in ctx.typed if t.invalid]
        if invalid and saved and not errors:
            for t in invalid:
                findings.append(
                    Finding(
                        detector=self.name,
                        severity="high",
                        title=f'Invalid value accepted in "{t.field}" on {page}',
                        description=f'The form accepted "{t.value}" in "{t.field}" '
                        f"({t.kind or 'text'} field) and saved it "
                        f"({saved[0][0]} {saved[0][1]} -> {saved[0][2]}) without any error.",
                        page=page,
                        url=ctx.before.url,
                        element=t.field,
                        request=f"{saved[0][0]} {saved[0][1].split('?')[0]}",
                        status=saved[0][2],
                    )
                )

        if self._is_submit(ctx) and ctx.typed and not invalid and errors and not saved:
            finding = self._valid_rejected(ctx, page, errors)
            if finding:
                findings.append(finding)
        return findings

    @staticmethod
    def _is_submit(ctx: StepContext) -> bool:
        a, el = ctx.action, ctx.element
        if a.action == "press" and a.text == "Enter":
            return True
        return a.action == "click" and el is not None and el.role == "button" and bool(SUBMIT_WORDS.search(el.name))

    def _valid_rejected(self, ctx: StepContext, page: str, errors: list[str]) -> Finding | None:
        button = ctx.element.name if ctx.element else "Enter"
        judged_by, reason = None, None
        if self.judge is not None:
            wrong, reason = self.judge.is_wrongly_rejected(page, ctx.typed, button, errors)
            if not wrong:
                return None
            judged_by = self.judge.model
        else:
            # No judge: only the unambiguous case, an error calling a well-formed value invalid.
            kinds = {t.kind for t in ctx.typed}
            obviously_wrong = any(
                re.search(rf"valid {kind}|{kind}.*(invalid|not valid)", m, re.I)
                for m in errors
                for kind in kinds
                if kind in ("email", "number", "tel", "url")
            )
            if not obviously_wrong:
                return None
        values = ", ".join(f'{t.field}="{t.value}"' for t in ctx.typed[-4:])
        return Finding(
            detector=self.name,
            severity="medium",
            title=f'Valid input rejected by "{button}" on {page}',
            description=f'Submitting valid test data ({values}) showed "{errors[0][:120]}".'
            + (f" Judge: {reason}" if reason else ""),
            page=page,
            url=ctx.before.url,
            element=button,
            message=errors[0][:200],
            judged_by=judged_by,
        )
