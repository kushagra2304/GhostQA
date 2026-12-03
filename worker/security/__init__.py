"""Security mode (Phase 6): passive checks over what the browser received while exploring.

Only for targets the user has proven they own (or local ones): see
worker/security/targets.py and the API's verification endpoints.
"""

from __future__ import annotations

from collections.abc import Callable

from worker.browser.session import BrowserSession, Observation
from worker.findings import Finding
from worker.security.checks import (
    Issue,
    check_cookies,
    check_forms,
    check_headers,
    check_libraries,
    check_secrets,
    check_transport,
)
from worker.security.fixes import fixes_for, why
from worker.security.osv import Vulnerabilities, query_osv
from worker.security.targets import is_local_target

_FORMS_JS = r"""
() => [...document.forms].filter(f => f.getAttribute('action')).map(f => ({
  action: f.action,
  method: (f.getAttribute('method') || 'get').toLowerCase(),
  fields: [...f.elements].filter(e => e.name || e.type === 'password')
    .map(e => e.type === 'password' ? 'password' : (e.name || e.type)),
  label: f.getAttribute('aria-label') || (f.querySelector('legend, label, h2, h3') || {}).innerText || '',
}))
"""


class SecurityScanner:
    def __init__(self, session: BrowserSession, lookup: Callable[[str, str], Vulnerabilities] = query_osv):
        self.session = session
        self.lookup = lookup
        self.local = is_local_target(session.base_url)
        self.https = session.base_url.startswith("https://")
        self.form_issues: list[Issue] = []
        session.capture_security = True

    def on_page(self, obs: Observation) -> None:
        try:
            forms = self.session.page.evaluate(_FORMS_JS)
        except Exception:
            return
        self.form_issues += check_forms(obs.url, forms, self.local)

    def issues(self) -> list[Issue]:
        cap = self.session.captured
        return [
            *check_headers(cap.documents, self.https),
            *check_cookies(cap.cookies, self.https),
            *check_secrets(cap.scripts, cap.pages, self.session.origin),
            *check_libraries(cap.scripts, self.lookup),
            *self.form_issues,
            *check_transport(self.session.base_url, self.local, cap.insecure_requests),
        ]

    def findings(self) -> list[Finding]:
        return [to_finding(i) for i in self.issues()]


def to_finding(issue: Issue) -> Finding:
    return Finding(
        detector=issue.kind,
        category="security",
        severity=issue.severity,
        title=issue.title,
        description=issue.description,
        page=issue.page,
        url=issue.url,
        element=issue.subject,
        message=issue.evidence,
        repro_steps=issue.repro,
        why=why(issue.kind),
        fixes=fixes_for(issue.kind),
        fix_suggestion="Pick your stack below for the exact change.",
    )


__all__ = ["SecurityScanner", "is_local_target", "to_finding"]
