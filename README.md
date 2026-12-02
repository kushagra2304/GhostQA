# GhostQA

An AI agent that tests your web app like a real user, finds bugs and security
gaps, and tells you how to fix them.

> **Status:** Phase 0 of 8 done: repo foundations and the BugShop benchmark
> target. The agent itself starts in Phase 1. See `GhostQA_Project_Plan.txt`.

## Repository layout

```
apps/web/          Next.js dashboard            (Phase 4)
apps/api/          FastAPI backend               (Phase 3)
worker/            agent, detectors, security    (Phases 1-2, 6-7)
mcp_server/        MCP tools                     (Phase 8)
benchmarks/
  bugshop/         demo store with 20 planted bugs + answer_key.yaml
  juice_shop/      OWASP Juice Shop config       (Phase 7)
infra/             docker-compose.yml
docs/              architecture, safety, detectors, limitations
tests/             Python tests
```

## Quick start

```bash
# Local services: Postgres, Redis, S3 storage (RustFS) and BugShop
docker compose -f infra/docker-compose.yml up -d              # BugShop clean
BUGS=all docker compose -f infra/docker-compose.yml up -d     # all 20 bugs on

# Python tooling
python -m venv .venv
.venv/Scripts/activate        # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -r requirements-dev.txt
python -m playwright install chromium
pytest
```

| Service  | URL |
|----------|-----|
| BugShop  | http://localhost:3000 |
| Postgres | `postgresql://ghostqa:ghostqa@localhost:5432/ghostqa` |
| Redis    | `redis://localhost:6379` |
| Storage  | S3 API http://localhost:9000, console http://localhost:9001, key `ghostqa` / `ghostqa-secret` |

## Benchmark target: BugShop

[`benchmarks/bugshop`](benchmarks/bugshop/README.md) is a small store with 20
bugs planted across all 9 QA detector types. Each bug is switched on at runtime
with `BUGS=all|none|<list>`. Every bug is confirmed by a Playwright script in CI:
all 20 show up with `BUGS=all`, and none do with `BUGS=none`.
