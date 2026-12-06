# Deploying GhostQA

```
 visitor ──> Vercel (dashboard, Next.js) ──HTTPS/WSS──> Google Cloud VM
                                                         ├─ Caddy (HTTPS, Let's Encrypt)
                                                         ├─ API (FastAPI)  ── Postgres, Redis, storage
                                                         ├─ 2 workers (Chromium)
                                                         └─ BugShop (demo target, internal only)
```

The dashboard is a static-friendly Next.js app on Vercel. Everything that runs browsers stays on
one VM, because scans need long-running processes with Chromium (not serverless functions).

## 1. The API and workers on Google Cloud

Needs: a Google Cloud project with billing (the free trial credit works) and `gcloud` signed in.

```bash
cd infra/deploy
PROJECT=my-gcp-project DASHBOARD_URL=https://ghostqa.vercel.app ./gcp-create-vm.sh
```

This creates an `e2-medium` Debian VM (about $25/month), opens ports 80/443, and on first boot
clones the repository and runs `setup.sh`, which:

- installs Docker,
- writes `infra/deploy/.env` with fresh random secrets (database, storage, JWT, the key that encrypts
  test-account passwords and GitHub tokens),
- starts `docker-compose.prod.yml` with `GHOSTQA_HOSTED=1` and the public demo on.

The API address is `https://<ip-with-dashes>.sslip.io` (sslip.io maps the name to the IP, so Caddy
can get a real certificate without buying a domain). To use your own domain, point an A record at
the VM and set `API_DOMAIN=api.example.com` in `.env`, then `docker compose -f docker-compose.prod.yml up -d`.

Optional in `.env`: `OPENROUTER_API_KEY` (for AI-explorer scans), `WORKERS=3`, `GHOSTQA_DEMO_PER_HOUR`.

Check: `curl https://<api>/health` → `{"status":"ok","database":"ok","redis":"ok"}`.

Any other Linux server with Docker works the same way: clone, then `DASHBOARD_URL=... ./setup.sh`.

## 2. The dashboard on Vercel

```bash
cd apps/web
vercel link                     # create the project (framework: Next.js, root: apps/web)
vercel env add NEXT_PUBLIC_API_URL production    # https://<api>.sslip.io
vercel deploy --prod
```

Or in the Vercel web UI: import the GitHub repository, set **Root Directory** to `apps/web`, and add
`NEXT_PUBLIC_API_URL`. If the dashboard's final address differs from the `DASHBOARD_URL` given to the
server, update `DASHBOARD_URL` in the VM's `.env` (it is the allowed CORS origin and the link used in
GitHub issues) and restart the API.

## 3. Check the demo

Open `https://<dashboard>/demo` and click **Run demo scan**. The scan starts within seconds: the
live view shows the browser's screen and the problems as they are found.

## Updating

```bash
gcloud compute ssh ghostqa --zone us-central1-a
cd /opt/GhostQA && sudo git pull && cd infra/deploy && sudo docker compose -f docker-compose.prod.yml up -d --build
```

Database migrations run automatically when the API starts.

## Safety on a public server

`GHOSTQA_HOSTED=1` turns off the localhost exemption, requires a verified domain for every scan, and
blocks the scan browser from private addresses. See [safety.md](safety.md#the-hosted-service-and-the-public-demo-phase-8).
For defence in depth, also block egress from the VM to `169.254.169.254` for the worker containers
if you do not need the metadata service.
