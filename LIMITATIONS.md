# Limitations

What GhostQA does not do (yet), and where it is weak. The numbers behind these are in
[docs/benchmarks.md](docs/benchmarks.md) and [docs/evals.md](docs/evals.md).

## Exploring

- **The AI explorer is measured only on BugShop, and in short runs.** The free
  model allows about 50 calls a day, so the AI benchmark is spread over several days
  (`benchmarks/ai_benchmark.py`); see [docs/evals.md](docs/evals.md) for what is finished.
  The detectors themselves are measured with a scripted tour: 20/20 on BugShop.
- **The no-AI crawler only follows links.** Apps whose navigation is buttons (many single-page apps)
  are barely explored by it: on OWASP Juice Shop it reached one page. The AI explorer clicks buttons
  and fills forms; the public demo uses the crawler because it is free and fast.
- **No CAPTCHA, 2FA, SSO or email links.** Give GhostQA a test account without them.
- **One browser (Chromium), one desktop viewport plus a 375 px phone check.** No Safari/Firefox, no
  tablet sizes, no touch gestures.
- Each scan starts from a clean browser and does not remember earlier scans.

## Finding bugs

- **Problems that leave no trace in the browser are invisible**: a wrong price, a wrong total, an
  email that is never sent, a slow background job. GhostQA sees errors, failed requests, broken
  links and images, dead buttons, crashes, bad form handling, sideways scrolling on phones and
  slow pages.
- **Visual bugs beyond overflow** (overlapping text, wrong colors, misaligned layouts) are not
  detected.
- "Valid input rejected" uses an LLM judge, so it can be wrong; everything else is plain code.

## Security mode

GhostQA is a careful QA engineer's check of a site you own, not a penetration test.

- **No attack payloads, by design**: no SQL/NoSQL/command injection, XSS, XXE, deserialization,
  SSRF or open-redirect testing. Use OWASP ZAP or Burp Suite for those.
- **Access control (IDOR)** needs two test accounts and only replays read-only GET requests that
  return JSON and that user A's own pages made. It does not guess ids, try writes (PUT/DELETE),
  or test admin-only routes. It assumes A and B share nothing.
- **Login rate limit** is tested only on the login form, with at most 15 attempts.
- **Exposed files** checks a fixed list of 22 paths (`.env`, `.git`, dumps, backups, listings,
  `/metrics`, API docs). It does not open listed files.
- **Libraries** are recognised by version banners in scripts the browser downloads; bundled code
  without banners and server-side packages are not checked.
- **CORS** is reported only when any Origin is reflected *with* credentials allowed.
- On OWASP Juice Shop: correct findings in 5 of 16 vulnerability categories, 0 false alarms; the
  misses are listed per category in [docs/benchmarks.md](docs/benchmarks.md).

## The platform

- **Single server.** The production setup is one VM with Docker Compose (API, workers, Postgres,
  Redis, storage). Workers scale with `WORKERS=n`; there is no autoscaling, no multi-region, no
  managed database backups (back up the Postgres and storage volumes yourself).
- **No teams or roles.** One user owns each project. No SSO.
- **GitHub only**, one repository per project. No Jira/Linear/Slack yet. Screenshot links inside
  GitHub issues expire after 30 days, or when the file is deleted (the link back to GhostQA does not).
- **Files are temporary on the hosted service.** Screenshots and video are deleted 7 days after a scan;
  the report stays.
- **Domain verification is checked once**, not periodically.
- **Hosted mode and DNS rebinding:** private-address checks resolve names when a request is made;
  blocking the workers' egress to private ranges with a firewall closes the remaining gap
  ([docs/safety.md](docs/safety.md)).
