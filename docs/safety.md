# Safety rules and where they are enforced

GhostQA drives a real browser against other people's software. These rules (plan
Part 3) make it hard to misuse, and each one is enforced in code, not only in policy.

| Rule | What it means | Where it is enforced |
|---|---|---|
| **R1** Ownership before security checks | Security mode runs only on sites the user has proven they own: a DNS TXT record `ghostqa-verify=<token>` or a file at `/.well-known/ghostqa-<token>.txt`. Localhost, private IPs and single-label hosts (e.g. Docker's `bugshop`) are the user's own machine and are exempt. | `apps/api/ghostqa_api/verification.py`, `worker/security/targets.py`; `POST /projects/{id}/runs` returns **403** for an unverified public domain; changing a project's URL clears verification; the CLI's `--security` refuses non-local targets. Redirects are not followed when checking the file, so another host cannot answer for the site. |
| **R2** QA mode = normal browsing | On unverified sites GhostQA only clicks, reads and fills forms with obviously fake data (`ghostqa+…@example.com`), at human pace. | `worker/agent/prompts.py` (rules + fake test data), `worker/browser/session.py` (pace) |
| **R3** Non-destructive | No deleting, no mass submissions, no attempts to crash the site, no attack payloads (no SQL/script injection). Link checks skip anything that looks like logout/delete/remove/cancel. Passive security checks read headers, cookies, scripts and forms the browser already received (S8 sends only a library name and version to OSV.dev). Active checks are read-only: S4 requests a fixed list of 22 paths, S5 replays GET requests only, S7 sends one GET with a test Origin. The single exception is S6, which sends at most 15 wrong-password logins, only for the owner's test account A, and stops at the first sign of a limit. | `worker/detectors/broken_links.py` (`DESTRUCTIVE`), `worker/security/checks.py`, `worker/security/active.py` (`EXPOSED_PATHS`, `RATE_LIMIT_ATTEMPTS`, GET-only `_get`), system prompt ("Never delete data or accounts") |
| **R4** Rate limits | At most ~2 actions and ~2 probes per second, and a hard cap of 3,000 requests to the target per run. Requests GhostQA sends itself (link checks, every active security request) are paced and counted against the same cap. Past the cap, requests are refused and the run stops (`stop_reason: request_cap`). | `worker/browser/session.py` (`MIN_ACTION_INTERVAL_S`, `MIN_PROBE_INTERVAL_S`, `MAX_REQUESTS_PER_RUN`, `spend_request`), `worker/agent/loop.py` |
| **R5** Stay in scope | Navigations to other origins are blocked (the browser stays on the page); new tabs/popups are closed. Active checks use browser contexts under the same guard, never follow redirects to another site, and only request same-origin URLs. | `BrowserSession._guard_navigation`, `_on_new_page`, `isolated_context`; `ActiveChecks._same_origin` |
| **R6** Audit log | Every scan start, and every verification attempt, records who, which project, what URL, when, and whether the user confirmed the terms. | `audit_log` table, `apps/api/ghostqa_api/routes.py` |
| **R7** Proof, not exploitation | Findings record the minimum evidence: a leaked key is stored redacted (`sk_live_…00`), cookies are shown with their value cut, an exposed `.env` is shown as its key names only, a directory listing as file names (the files are not opened), and an IDOR as a short excerpt of the test account's data. Nothing is used beyond showing that the problem exists. | `worker/security/checks.py` (`redact`, cookie evidence), `worker/security/active.py` (`_exposed_issue`, `_excerpt`) |
| **R8** Terms of use | Starting a security scan requires ticking "I own this site or have written permission from its owner to test it"; the API rejects security runs without `accept_terms: true` (**400**). | dashboard project page, `RunIn.accept_terms`, `routes._start` |

## "Couldn't this be used for hacking?"

Security mode cannot be pointed at a site you do not control (R1), and even on
your own site it does not attack. The passive checks look at what any visitor's browser
already receives. The active checks (Phase 7) are bounded:

- **Access control (S5)** uses only the two test accounts the owner gives. User B replays
  user A's read-only GET requests, so the worst outcome is that B *reads* A's test data,
  which is exactly the proof needed. Nothing is written or deleted, and real users' data is
  never requested: the object ids come from A's own pages.
- **Login rate limit (S6)** sends at most 15 wrong passwords, only for test account A,
  at ~2 per second, and stops at the first 429, lockout or CAPTCHA. A site that does
  rate-limit may lock test account A for a while, so this check runs last.
- **Exposed files (S4)** requests 22 well-known paths once each, logged out.
- **CORS (S7)** sends one GET with a made-up Origin.

All of this goes through the same request cap (R4) and runs only after the terms are
accepted (R8). No injection payloads are sent, ever: see the Juice Shop scorecard in
[benchmarks.md](benchmarks.md) for what that deliberately leaves out.

## Known limits

- DNS verification checks the host and, for `www.example.com`, the parent domain.
  It does not re-check periodically yet; changing the project URL resets it.
- The request cap counts requests to the target's origin (pages, scripts, API calls,
  link checks, active security requests), not requests to third-party CDNs.
- S5 assumes users A and B should not share data. If the app legitimately shares an
  object between them (same team), a finding on it is a false alarm: give two accounts
  that share nothing.
