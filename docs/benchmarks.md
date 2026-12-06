# Benchmarks

Two targets, both run locally:

1. **BugShop** (`benchmarks/bugshop`) is our own shop with an answer key: 20 planted QA bugs and
   11 planted security issues, each switched on with `BUGS`. It measures recall and false alarms exactly.
2. **OWASP Juice Shop** is a well-known, deliberately vulnerable app made for testing security tools.
   We did not write it, so it shows what GhostQA finds and misses on someone else's code.

Agent-quality evals (tokens per step, precision of the detectors) are in [evals.md](evals.md).

## BugShop security mode (2026-12-04)

`python benchmarks/score.py --tour --security --bugs all|none`. This uses the scripted tour, so no AI
quota is spent. The security checks don't depend on how pages were reached: the passive checks read
what the browser received, and the active checks log in with the two test accounts themselves.

| Check | Planted issue | Found |
|---|---|---|
| S1 headers | SEC-01 no CSP, SEC-02 can be framed, SEC-03 no nosniff | 3/3 |
| S2 cookies | SEC-04 session cookie readable by scripts | 1/1 |
| S3 secrets | SEC-05 Stripe live key in a served script | 1/1 |
| S4 exposed files | SEC-09 `/.env` downloadable | 1/1 |
| **S5 access control** | **SEC-08 any logged-in user can read any order (IDOR)** | **5/5 runs** |
| S6 login rate limit | SEC-10 unlimited wrong passwords | 1/1 |
| S7 CORS | SEC-11 any Origin reflected, with credentials | 1/1 |
| S8 libraries | SEC-06 jQuery 1.12.4 (OSV.dev: fixed in 3.5.0) | 1/1 |
| S9 transport | SEC-07 form posts to plain HTTP | 1/1 |

- **11/11 found, 100% precision.** All 11 findings come with fixes for Next.js, Express,
  Django/FastAPI and Nginx.
- **Clean BugShop: 0 security false alarms.** The clean app gives bob a 404 for alice's order,
  answers the 6th wrong password with 429, serves no `/.env` and sends no CORS headers. The
  active checks ran in that mode too, and their silence is what is being measured.
- **IDOR reliability (definition of done for Phase 7): found in 5 out of 5 runs** (`--repeat 5`).
  The evidence always shows alice's own order 1001 read by bob, and a 401 when logged out.
- CI runs the tour in both modes and fails on any security miss or false alarm. The active checks
  are also tested end to end against a tiny two-user shop in `tests/test_active_security.py`.

## The public demo (2026-12-06)

What a visitor sees on `/demo`: the no-AI crawler, at most 40 steps, BugShop with every bug on. These
are not recall numbers (the crawler cannot log in, check out or fill forms), only what the demo shows.

| Demo scan | Time | Findings |
|---|---|---|
| Find bugs (QA) | 94 s, first step after ~35 s | 10: a page that never loads, a 500 from the reviews API, broken links and images, JavaScript errors, a page too wide for phones |
| Find security holes | 3 min | 20, including **10 of the 11 planted security holes**: the IDOR (alice's order read by bob), the leaked Stripe key, `/.env`, unsafe CORS, no login rate limit, jQuery 1.12.4, a form posting over plain HTTP, missing headers. Missed: the session cookie readable by scripts (SEC-04), because the crawler never logs in, so it never receives that cookie (the access-control check logs in in its own browser context) |

## OWASP Juice Shop scorecard (v20.5.0, 2026-12-04)

```
docker compose -f benchmarks/juice_shop/docker-compose.yml up -d
python benchmarks/juice_shop/run.py
```

Setup:
- Explorer: the no-AI crawler. It is free and repeatable; the AI explorer was not used because the
  free model quota allows about 50 calls a day.
- Security mode with two of Juice Shop's built-in users as test accounts: jim (user A) and bender (user B).
- One run took 61 s and sent 760 requests to the target. The cap is 3,000.

Results come from `benchmarks/results/juice_shop.jsonl`. Two runs on fresh containers gave identical
findings.

Juice Shop keeps its own list of 118 known vulnerabilities ("challenges") in 16 categories, and marks
one as solved when someone exploits it. Comparing that list before and after our run is an
independent check: it shows which vulnerabilities GhostQA's requests actually demonstrated. Logging in
as jim with the password we were given marks "Login Jim" as solved; that one is excluded.

### What GhostQA reported

| Finding | Severity | Verdict |
|---|---|---|
| Other users' data is readable: `/rest/basket/{id}`. Bender reads jim's basket; logged out gets 401 | critical | ✅ Correct. Juice Shop marked **"View Basket"** solved |
| Exposed public directory listing: `/ftp` (acquisitions.md, package.json.bak, incident-support.kdbx, coupons_2013.md.bak, …) | medium | ✅ Correct. This is where the "Confidential Document" and "Forgotten Backup" challenges live |
| Exposed server metrics: `/metrics` | low | ✅ Correct. Juice Shop marked **"Exposed Metrics"** solved |
| Unlimited login attempts: `POST /rest/user/login` (15 wrong passwords, all 401, none slowed) | medium | ✅ Correct. This is what makes Juice Shop's "Password Strength" brute-force challenge possible |
| No Content-Security-Policy | medium | ✅ Correct. No CSP header is sent, which is why Juice Shop's XSS challenges work |
| Exposed API documentation: `/api-docs` | low | ⚠️ Debatable. The Swagger page is public on purpose; it is information disclosure at most |

**False alarms: 0 (1 debatable).** Juice Shop answers 200 with its app page for any unknown path
(`/.env`, `/.git/config`, `/backup.sql`, `/phpinfo.php` …). GhostQA checks the content, not only the
status code, so it rejected all of them. Juice Shop sends `Access-Control-Allow-Origin: *` without
credentials, which is not exploitable, and GhostQA correctly did not report it.

### By category

**Something correct was found in 5 of 16 categories.** Two of them were confirmed by Juice Shop's own
challenge tracker.

| Juice Shop category (challenges) | Result | Why |
|---|---|---|
| Broken Access Control (13) | ✅ Found | Basket IDOR, by replaying jim's requests as bender. The other 12 need writes (forging feedback, changing a basket), guessing hidden admin routes, or CSRF/SSRF payloads. GhostQA only replays read-only GETs |
| Broken Authentication (10) | ✅ Found | No login rate limit. It does not guess passwords, reset others' passwords, or decode JWTs |
| Observability Failures (4) | ✅ Found | `/metrics`. Missed the access logs under `/support/logs`, which is not on the fixed path list |
| Security Misconfiguration (5) | ✅ Found | Missing CSP. One of our requests also made Juice Shop show an unhandled error page ("Error Handling" got marked solved), but GhostQA did not report it: active probes are not watched by the QA error detectors yet |
| Sensitive Data Exposure (17) | ✅ Found | `/ftp` listing. GhostQA reports that the listing is public but does not open the files (R7: minimum evidence), so it can't tell that `acquisitions.md` is confidential |
| Broken Anti Automation (4) | ❌ Missed | CAPTCHA bypass and similar need repeated form submissions; out of scope (R3) |
| Cryptographic Issues (5) | ❌ Missed | Weak hashes and guessable coupons need offline analysis of data |
| Improper Input Validation (12) | ❌ Not tested | Zero-star feedback, negative basket quantities: GhostQA's form checks flag such inputs (BugShop's negative cart quantity, BUG-17), but the crawler could not reach Juice Shop's forms (see below) |
| Injection (14) | ❌ By design | GhostQA never sends attack payloads (SQL, NoSQL, command): R3 |
| Insecure Deserialization (3) | ❌ By design | Same: needs crafted payloads |
| Miscellaneous (6) | ❌ Missed | Puzzles (score board, easter eggs), not checks a scanner makes |
| Security through Obscurity (3) | ❌ Missed | Needs reverse-engineering hidden routes and files |
| Unvalidated Redirects (2) | ❌ Missed | Needs sending crafted redirect targets |
| Vulnerable Components (9) | ❌ Missed | S8 identifies libraries in scripts the browser downloads, by version banner. Juice Shop's vulnerable packages run on the server or are bundled without banners. (The vulnerable versions are visible in `/ftp/package.json.bak`, which GhostQA listed but did not read) |
| XSS (9) | ❌ By design | No payloads. The missing CSP that makes them exploitable *was* reported |
| XXE (2) | ❌ By design | Needs crafted XML uploads |

### Honest notes

- **The crawler explored only one page of Juice Shop.** It is an Angular app whose navigation is
  buttons, not links, behind a welcome dialog, and the no-AI crawler only follows links. User A's
  look-around for the access-control check does better: it also reads Angular `routerLink`
  attributes, closes the dialog, and found jim's basket. An AI-explorer run is the next step when
  quota allows. It should help with input validation, not with the "by design" categories.
- GhostQA is not a penetration-testing tool and does not try to be. It covers what a careful QA
  engineer could check on a site they own, without attacking it: misconfiguration, exposure, and
  access control between real accounts. The "by design" rows are deliberate (see
  [safety.md](safety.md)). Tools like OWASP ZAP or Burp Suite cover injection.
- Juice Shop's challenge count is not the right denominator for recall. Many challenges are puzzles,
  and some need several steps of real exploitation. We report categories and verify each finding by
  hand instead.
