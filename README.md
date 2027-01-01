# GhostQA

An AI agent that tests your web app like a real user, finds bugs and security
gaps, and tells you how to fix them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/home-dark.png">
  <img src="docs/media/home-light.png" alt="The GhostQA home page: seven problems marked on a page of the BugShop test store">
</picture>

**[Watch the 90-second demo](docs/media/ghostqa-demo.webm)** · [Set it up in 3 commands](#setup) ·
[Results](#results) · [How it works](#how-it-works) · [Limitations](LIMITATIONS.md)

- **Explores on its own.** A vision model looks at each screen and decides what to click, type or open next.
- **Reports bugs you can act on.** Each one has a screenshot, a video clip, steps to reproduce and a suggested fix.
- **Checks security too.** With two test accounts it finds pages where one user can read another user's data.
- **Runs free on your computer.** It uses free AI models by default, and there is also a crawler that needs no AI.

![A live scan: GhostQA explores BugShop and problems appear as they are found](docs/media/live-view.gif)

**Built with:** Python, FastAPI, Playwright, Next.js, PostgreSQL, Redis, Docker, WebSockets, MCP, OpenRouter.

## Results

| | Result |
|---|---|
| BugShop, 20 planted bugs (detectors, scripted tour) | **20/20 found, 100% precision, 0 false alarms** on the clean app |
| BugShop, 11 planted security holes | **11/11**, broken access control (IDOR) found in **5/5** runs |
| OWASP Juice Shop (not written by us) | correct findings in **5 of 16** vulnerability categories, **0 false alarms** |
| Agent cost | **36% fewer tokens per step** with the same decisions ([evals](docs/evals.md)) |
| AI explorer on its own | see [evals](docs/evals.md#the-ai-explorer-on-its-own); [replay a real AI run](apps/web/app/replay/page.tsx) at `/replay` |

Details: [docs/benchmarks.md](docs/benchmarks.md) · what it cannot do: [LIMITATIONS.md](LIMITATIONS.md) ·
how it stays safe: [docs/safety.md](docs/safety.md).

| Watching a scan live | The report | One finding |
|---|---|---|
| ![Live view](docs/media/05-live-with-findings.png) | ![Report](docs/media/06-report.png) | ![Finding](docs/media/08-finding.png) |

## Setup

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) and Git. Open Docker Desktop first and
wait until it says **Engine running**.

**Windows (PowerShell)**

```powershell
git clone https://github.com/kushagra2304/GhostQA.git
cd GhostQA
$env:BUGS="all"; docker compose -f infra/docker-compose.yml up -d --build
```

**macOS / Linux**

```bash
git clone https://github.com/kushagra2304/GhostQA.git
cd GhostQA
BUGS=all docker compose -f infra/docker-compose.yml up -d --build
```

The first build takes several minutes. `BUGS=all` turns on the bugs planted in BugShop, the demo store; without it
the store is clean and a scan has almost nothing to find.

### Your first scan

1. Open [localhost:3200](http://localhost:3200). The home page shows what GhostQA does and what it checks.
2. Click **Run the live demo**, then **Run demo scan**. No account or key needed.
3. Open [localhost:3200/replay](http://localhost:3200/replay) to step through a recorded run of the AI explorer.

### Scan your own site with the AI explorer

1. Get a free key at [openrouter.ai/keys](https://openrouter.ai/keys).
2. Open [localhost:3200](http://localhost:3200), create an account and add the key in **Settings**.
3. Add your site as a project, choose **AI explorer** and start a scan.

Free OpenRouter accounts get about 50 AI requests a day and each step uses at least one, so start with 30 steps.
If the free model's provider is down, the scan moves on to other free models by itself, never to a paid one. Only
scan sites you own or have permission to test.

Instead of adding a key in Settings, you can copy `.env.example` to `.env` and put `OPENROUTER_API_KEY` there.
Every user of your copy who has no key of their own then uses yours.

### Addresses

| Service | URL |
|---|---|
| Dashboard | http://localhost:3200 |
| API docs | http://localhost:8100/docs |
| BugShop (demo store) | http://localhost:3000, or `http://bugshop:3000` as a scan target |
| Postgres | `postgresql://ghostqa:ghostqa@localhost:5433/ghostqa` |
| Redis | `redis://localhost:6379` |
| Storage | S3 API http://localhost:9000, console http://localhost:9001, key `ghostqa` / `ghostqa-secret` |

### Stop and update

```bash
docker compose -f infra/docker-compose.yml down             # stop; your scans are kept (adding -v deletes them)
docker compose -f infra/docker-compose.yml up -d --build    # after a git pull (set BUGS=all again for the demo)
python infra/demo_video.py --out demo-recording             # record the demo video and GIF again (needs Development below)
```

### If something goes wrong

| What you see | What to do |
|---|---|
| `open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified` | Docker Desktop is not running. Open it, wait for **Engine running**, try again. |
| `port is already allocated` | Another program uses that port. Close it, or change the first number under `ports` in `infra/docker-compose.yml`. |
| The demo scan finds almost nothing | BugShop was started without `BUGS=all`. Run the start command again with it. |
| "The AI model's provider is not responding" | The free models are down. Try again in a few minutes, or use **Quick crawl (no AI)**. |
| "The AI model's request limit was reached" | The free daily limit is used up. It resets at 00:00 UTC. |
| The dashboard still looks old after an update | Reload the page with Ctrl+F5. |
| Anything else | `docker compose -f infra/docker-compose.yml logs api worker` |

### Development

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m playwright install chromium
pytest
```

## How it works

```mermaid
flowchart LR
    U[You / a visitor] --> W[Dashboard<br/>Next.js on Vercel]
    C[Claude or any MCP client] --> M[MCP server]
    W -- REST + WebSocket --> A[API<br/>FastAPI]
    M -- REST --> A
    A --> DB[(Postgres)]
    A -- enqueue --> Q[(Redis queue)]
    Q --> K[Workers<br/>one Chromium per scan]
    K -- live events --> Q
    Q -- pub/sub --> A
    K --> S[(S3 storage<br/>screenshots, video, HAR)]
    K <--> T[The site under test]
    K -. decide next action .-> L[LLM via OpenRouter<br/>or the no-AI crawler]
    A -- File issue --> G[GitHub]
```

Each step the agent **observes** (screenshot + numbered list of the page's elements), **decides**
(one JSON action from the LLM), **acts** (Playwright), and plain-code **detectors** check what
happened. Security mode adds passive checks on everything the browser received and active,
read-only checks with two test accounts. Everything a finding needs to be trusted (screenshot,
video position, network log, steps to reproduce) is recorded as it happens.

## Repository layout

```
apps/web/          Next.js dashboard and live view
apps/api/          FastAPI backend, DB models, queue, storage
worker/            agent, detectors, security
mcp_server/        MCP server for Claude / MCP clients
benchmarks/
  bugshop/         demo store with 20 planted bugs + answer_key.yaml
  juice_shop/      OWASP Juice Shop config
infra/             docker-compose.yml, deploy/ (Oracle or Google Cloud + Vercel)
docs/              benchmarks, evals, safety, deploy, mcp
LIMITATIONS.md     what GhostQA does not do
tests/             Python tests
```

## The dashboard

After [setup](#setup), open **http://localhost:3200**. Click **Sign in**, create an account, add a project (the demo shop is `http://bugshop:3000`), start a scan.

- **Light and dark mode:** follows your system setting until you pick one with the button in the header. Printed
  reports are always light.
- **Live view:** the agent's current screen, step counter, problems as they are found, and every
  action with the agent's reason. Fed by a WebSocket (`/runs/{id}/live`) that replays recent events
  and then streams new ones from Redis pub/sub.
- **Report:** problems by severity with plain-language explanations, filters, dismiss/reopen, the
  full run video, and every action taken. Export as Markdown or save as PDF (print view).
- **Finding:** what happened, the screenshot from that moment, a video clip starting just before
  it, steps to reproduce, how to fix it, and technical details for the developer.
- Screenshots and video come from object storage through short-lived signed links from the API
  (with byte ranges so the video can seek).

## The platform

```
 client ──REST──> FastAPI (:8100) ──> Postgres (users, projects, runs, steps, findings, audit log)
                     │  enqueue
                     v
                  Redis queue (RQ) ──> worker containers (one browser per scan, one forked process per job)
                     ^                     │  steps, screenshots, video, HAR, findings
                     └── live events ──────┤  (Redis pub/sub + replay list)
                                           └──> S3 storage (RustFS locally)
```

```bash
docker compose -f infra/docker-compose.yml up -d --build      # API, 2 workers, Postgres, Redis, storage, BugShop
open http://localhost:8100/docs                               # interactive API docs
python infra/smoke_test.py                                    # 2 parallel scans + kill-a-worker test
```

- **Runs** go `queued -> running -> done | failed | stopped`. Every change is one conditional
  `UPDATE`, so two workers can never claim the same run and a finished run never reopens.
- **Crash safety:** a worker writes a heartbeat every 10s; if it dies, the API's reaper marks the
  run failed within ~45-55s (`stop_reason: worker_lost`). `POST /runs/{id}/retry` starts it again.
- **Stop:** a queued run stops at once; a running run stops after its current step.
- **Model:** any OpenRouter model, or `"crawler"`, a free no-LLM link crawler (baseline / smoke tests).
- Inside the stack the target is `http://bugshop:3000`. Postgres is on host port **5433**, the API on **8100**.

## Explore an app

```bash
pip install -r requirements-dev.txt         # installs the `ghostqa` command
python -m playwright install chromium
cp .env.example .env                        # then put your OpenRouter key in .env

ghostqa explore http://localhost:3000 --max-steps 100
ghostqa explore http://localhost:3000 --headed --max-cost 0.20   # watch the browser
python benchmarks/bugshop/check_explore.py runs/<run-id>/run.json  # did it cover the main flows?
```

Each step, the agent **observes** (screenshot + a numbered list of the page's
interactive elements), **remembers** (pages and screens seen, actions tried per
screen), **decides** (the LLM returns one JSON action, validated with Pydantic and
retried once), **acts** (Playwright, by element number, never raw selectors) and
**checks** (did the URL, page or network change? console errors? failed requests?).

Guard rails: hard `max_steps` and `max_cost_usd` budgets; the same action on the
same screen at most twice (then the model is told, then overridden); stop after
20 steps without a new screen; same-site only (other domains and popups are
blocked); about 2 actions per second at most; clearly fake test data.

Every run writes `runs/<run-id>/run.json` and one screenshot per step, and is
traced with [Agent Doctor](https://github.com/kushagra2304/agent-doctor):
`agent-doctor show last`, `agent-doctor analyze last`.

The model is any OpenRouter model (`--model`). Default: the free
`nvidia/nemotron-3.5-super-vl:free` (vision + JSON output, $0, rate-limited). Dashboard scans fall back to other free
models when its provider is down (`GHOSTQA_FALLBACK_MODELS`).

## Bug detection

Nine plain-code detectors watch every step (`worker/detectors/`, one file each):

| Detector | Finds |
|---|---|
| console_error | uncaught exceptions and `console.error` |
| failed_request | API calls that return 5xx/404 or fail (expected 401/409 validation replies are not bugs) |
| broken_link | same-site links that return 4xx/5xx (each checked once, paced, never logout/delete links) |
| broken_image | images that do not load |
| dead_button | clicks with no navigation, no page change and no request (form validation blocks excluded) |
| page_crash | error screens, pages emptied by an exception, pages that never finish loading |
| form_problem | invalid input saved (`abc` as an email, `-3` as a quantity); valid input rejected (LLM judge) |
| mobile_layout | pages that scroll sideways at 375px, with the element that does not fit |
| slow_page | requests or page loads over 5 seconds |

The same bug seen many times becomes one finding. Each finding has a screenshot
from the moment it happened, its position in the run video, the network log (HAR),
steps to reproduce generated from the step log, and a fix hint. Output:
`runs/<id>/findings.json` and `findings.md`.

### Results on BugShop

| Run | Recall (20 planted bugs) | Precision | False alarms (clean app) | Cost |
|---|---|---|---|---|
| Scripted tour (perfect exploration, measures the detectors alone) | **20/20 (100%)** | **100%** | **0** | $0 |
| AI explorer on its own | see [docs/evals.md](docs/evals.md#the-ai-explorer-on-its-own) | | | |

```bash
python benchmarks/score.py --tour --bugs all --url http://localhost:3000      # detectors alone
python benchmarks/score.py --explore --bugs all --url http://localhost:3000   # the real agent
python benchmarks/score.py --run runs/<id> --bugs none                        # score a finished run
python benchmarks/ai_benchmark.py                                             # AI benchmark, resumes daily
python benchmarks/publish_replay.py runs/<id>                                 # put an AI run on /replay
```

## Security mode

Only on sites you have proven you own (DNS TXT record or `.well-known` file; localhost and
private networks are exempt), and only after confirming you have permission. It never sends
attack payloads and never changes data.

| Check | Looks for |
|---|---|
| S1 headers | missing Content-Security-Policy, clickjacking protection, nosniff, HSTS (HTTPS sites) |
| S2 cookies | session cookies without HttpOnly / SameSite (/ Secure on HTTPS) |
| S3 secrets | Stripe, AWS, OpenAI, Anthropic, GitHub, Slack keys and private keys in served JS/HTML (stored redacted) |
| S4 exposed files | `.env`, `.git`, database dumps, backups, directory listings, `/metrics`, API docs (checked by content, so app pages that answer 200 for any path are not reported) |
| **S5 access control** | **with two test accounts: logs in as A, records A's private API calls (`/api/orders/1001`), replays them as B and logged out. If B gets A's data: critical IDOR finding with all three requests as evidence** |
| S6 login rate limit | 15 wrong passwords for test account A; reported if none is blocked or slowed |
| S7 CORS | the API echoes any Origin with credentials allowed |
| S8 libraries | jQuery, lodash, moment, Bootstrap, AngularJS, Vue, Handlebars, DOMPurify versions with known CVEs ([OSV.dev](https://osv.dev)), with the minimum safe version |
| S9 plain HTTP | forms that post over HTTP (or to another site), mixed content, public sites without HTTPS |

Every security finding says why it matters and gives the fix for **Next.js, Express,
Django/FastAPI and Nginx**. Results ([docs/benchmarks.md](docs/benchmarks.md)):

- **BugShop** (11 planted issues): 11/11 found, 100% precision, 0 false alarms on the clean
  app. The IDOR was found in 5 out of 5 runs.
- **OWASP Juice Shop**: correct findings in 5 of 16 vulnerability categories, 0 false alarms. Two
  were confirmed by Juice Shop's own challenge tracker ("View Basket", "Exposed Metrics"). The
  misses are written down too.

```bash
ghostqa explore http://localhost:3000 --security \
  --account alice@bugshop.test:password123 --account bob@bugshop.test:password123
python benchmarks/juice_shop/run.py     # after: docker compose -f benchmarks/juice_shop/docker-compose.yml up -d
```

How each safety rule is enforced: [docs/safety.md](docs/safety.md).

## Integrations and launch

- **GitHub issues.** Link a repository on the project page. Each finding gets a **File GitHub
  issue** button: the issue has the description, steps to reproduce, the screenshot, the fix and a
  link back. Without a token it opens GitHub's new-issue page already filled in; with a
  fine-grained token ("Issues: read and write" on that repo, stored encrypted) GhostQA creates it
  and marks the finding filed. Security findings are never filed automatically in a public repo.
- **MCP server** (`ghostqa-mcp`): `list_projects`, `list_runs`, `scan_status`, `get_findings`,
  `explain_finding`, `start_scan` (localhost/verified only). Setup for Claude Code and Claude
  Desktop: [docs/mcp.md](docs/mcp.md).
- **Bring your own OpenRouter key.** Each user adds their key in **Settings**; it is checked with
  OpenRouter, stored encrypted, and their AI scans run on it (any OpenRouter vision model). On the
  hosted service the server's key is never spent on users' scans unless `GHOSTQA_SHARE_SERVER_KEY=1`.
- **Public demo.** `/demo` lets anyone start a scan of BugShop (QA or security) with a read-only
  token; scans are shared, use the free crawler, and are limited per hour.
- **Deploy.** Dashboard on Vercel; API, workers, Postgres, Redis and storage on one server (Oracle
  Cloud's free ARM tier or Google Cloud) with automatic HTTPS. `GHOSTQA_HOSTED=1` makes a public server refuse private addresses and
  require a verified domain for every scan: [docs/deploy.md](docs/deploy.md).

## Evals

[docs/evals.md](docs/evals.md) has the method and all numbers. Highlights:

| Change | Measured how | Result |
|---|---|---|
| `lean` config (640px screenshot, compact element list, shorter memory) is the new default | Same 8 BugShop screens sent to the model under each config | input tokens/step **2,475 → 1,590 (−36%)**, same choice as before on 8/8 screens, 2.8s → 2.3s |
| A hung page is reported once, not also as "slow" | Crawler baseline vs answer key | precision **91% → 100%** |
| Traced actions name the page and element | Agent Doctor analysis | removes false "duplicate action" signals |

```bash
python benchmarks/fixed_eval.py capture && python benchmarks/fixed_eval.py run   # config comparison
python benchmarks/score.py --explore --bugs all --repeat 5 --config lean          # full runs, mean and spread
```

## Benchmark target: BugShop

[`benchmarks/bugshop`](benchmarks/bugshop/README.md) is a small store with 20
bugs planted across all 9 QA detector types. Each bug is switched on at runtime
with `BUGS=all|none|<list>`. Every bug is confirmed by a Playwright script in CI:
all 20 show up with `BUGS=all`, and none do with `BUGS=none`.
