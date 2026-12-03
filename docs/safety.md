# Safety rules and where they are enforced

GhostQA drives a real browser against other people's software. These rules (plan
Part 3) make it hard to misuse, and each one is enforced in code, not only in policy.

| Rule | What it means | Where it is enforced |
|---|---|---|
| **R1** Ownership before security checks | Security mode runs only on sites the user has proven they own: a DNS TXT record `ghostqa-verify=<token>` or a file at `/.well-known/ghostqa-<token>.txt`. Localhost, private IPs and single-label hosts (e.g. Docker's `bugshop`) are the user's own machine and are exempt. | `apps/api/ghostqa_api/verification.py`, `worker/security/targets.py`; `POST /projects/{id}/runs` returns **403** for an unverified public domain; changing a project's URL clears verification; the CLI's `--security` refuses non-local targets. Redirects are not followed when checking the file, so another host cannot answer for the site. |
| **R2** QA mode = normal browsing | On unverified sites GhostQA only clicks, reads and fills forms with obviously fake data (`ghostqa+…@example.com`), at human pace. | `worker/agent/prompts.py` (rules + fake test data), `worker/browser/session.py` (pace) |
| **R3** Non-destructive | No deleting, no mass submissions, no attempts to crash the site. Link checks skip anything that looks like logout/delete/remove/cancel. Security checks are passive: they read headers, cookies, scripts and forms the browser already received, and send nothing extra to the target (S8 sends only a library name and version to OSV.dev). | `worker/detectors/broken_links.py` (`DESTRUCTIVE`), `worker/security/checks.py`, system prompt ("Never delete data or accounts") |
| **R4** Rate limits | At most ~2 actions and ~2 link checks per second, and a hard cap of 3,000 requests to the target per run; past the cap requests are refused and the run stops (`stop_reason: request_cap`). | `worker/browser/session.py` (`MIN_ACTION_INTERVAL_S`, `MIN_PROBE_INTERVAL_S`, `MAX_REQUESTS_PER_RUN`), `worker/agent/loop.py` |
| **R5** Stay in scope | Navigations to other origins are blocked (the browser stays on the page); new tabs/popups are closed. | `BrowserSession._guard_navigation`, `_on_new_page` |
| **R6** Audit log | Every scan start, and every verification attempt, records who, which project, what URL, when, and whether the user confirmed the terms. | `audit_log` table, `apps/api/ghostqa_api/routes.py` |
| **R7** Proof, not exploitation | Findings record the minimum evidence: a leaked key is stored redacted (`sk_live_…00`), cookies are shown with their value cut. Nothing is used beyond showing that the problem exists. | `worker/security/checks.py` (`redact`, cookie evidence) |
| **R8** Terms of use | Starting a security scan requires ticking "I own this site or have written permission from its owner to test it"; the API rejects security runs without `accept_terms: true` (**400**). | dashboard project page, `RunIn.accept_terms`, `routes._start` |

## "Couldn't this be used for hacking?"

Security mode cannot be pointed at a site you do not control (R1), and even on
your own site it does not attack: it looks at what any visitor's browser already
receives (R3). The active checks planned for Phase 7 (broken access control with
two test accounts, a capped login rate-limit test, exposed-file probes) only run
under the same verification and request caps, and only against the test accounts
the owner provides.

## Known limits

- DNS verification checks the host and, for `www.example.com`, the parent domain.
  It does not re-check periodically yet; changing the project URL resets it.
- The request cap counts requests the browser makes to the target's origin
  (pages, scripts, API calls, link checks), not requests to third-party CDNs.
