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

## The hosted service and the public demo (Phase 8)

On a public server, "localhost" is the server itself: GhostQA's database, storage, its API and
the cloud provider's metadata service. A deployment sets `GHOSTQA_HOSTED=1` (the production
compose file does), which changes R1:

| Rule | What it means | Where it is enforced |
|---|---|---|
| No private targets | Projects pointing at localhost, private or link-local addresses, `.internal` names, Docker service names, or public names that resolve to a private address cannot be scanned in any mode, and cannot be "verified". | `worker/security/targets.py` (`is_private_url`), `verification.scan_blocked_reason`, `security_allowed` |
| Every scan needs a verified domain | Not only security scans: on a shared server, QA scans of someone else's site would come from our IP. | `routes._start` returns **403** |
| No SSRF through verification | The `.well-known` check refuses private addresses before fetching. | `verification.check_file` |
| No SSRF through the scan browser | Requests from the scanned page to private addresses are aborted (`blocked_private` event), so a site cannot make the worker load `http://storage:9000/…` or `169.254.169.254` and show it in a screenshot. | `BrowserSession._guard_navigation` (`block_private`) |
| The demo is read-only | Visitors to `/demo` get a token for a shared demo account with one project, the bundled BugShop. Every non-GET request with that token is refused (**403**), so visitors cannot add projects, scan other sites, dismiss findings or file issues. Demo scans use the free crawler with a step budget, one runs at a time per mode, and at most `GHOSTQA_DEMO_PER_HOUR` start per hour. | `ghostqa_api/demo.py`, `deps.current_user` |
| Sign-in and signup limits | Wrong passwords are limited per account and address (10 in 15 minutes) and per address (50 in 15 minutes); new accounts per address (5 an hour). Over the limit the API answers **429** with `Retry-After`. This is the same protection check S6 looks for on other sites. | `ghostqa_api/limits.py` (`LoginAttempt`, `check_signup`) |
| Fair use | Each user can have 1 active scan, start 5 in 24 hours, and use up to 100 steps per scan (configurable). Deleting a project does not give scans back. | `ghostqa_api/limits.py` (`check_scan`), `routes._start` |
| Old files are deleted | A finished scan's screenshots, video and network log are deleted after 7 days (`GHOSTQA_KEEP_FILES_DAYS`), and straight away when its project is deleted. The report stays. | `ghostqa_api/cleanup.py` |
| The worker is locked down | It opens websites we do not control, so it runs as a normal user that cannot change the code, without Linux capabilities, and with limits on memory and processes. | `infra/Dockerfile.python`, `infra/deploy/docker-compose.prod.yml` |
| GitHub issues | Tokens are stored encrypted and never returned. Security findings are never filed automatically in a public repository (an issue there would publish the attack); GhostQA points to GitHub's private security advisories instead. | `ghostqa_api/github.py`, `routes.file_issue` |
| MCP server | An AI assistant can start scans only on localhost/private targets (self-hosted) or verified domains, even in QA mode, and needs `i_own_this_site=true` (the user's own statement) for security mode. | `mcp_server/server.py` (`start_scan`) |

Known limit: Chromium's own sandbox is off inside the worker container (Docker blocks what it needs), so
the container is the barrier between a website and the server. Keep Docker and the server updated.

Known limit: name resolution is checked when a request is made and cached for the run, so a
DNS-rebinding domain could in theory switch addresses between the check and the browser's own
lookup. A firewall rule that blocks the workers' egress to private ranges closes this fully.
