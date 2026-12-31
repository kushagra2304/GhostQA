# Deploying GhostQA

```
 visitor ──> Vercel (dashboard, Next.js) ──HTTPS/WSS──> One server (Oracle or Google Cloud)
                                                         ├─ Caddy (HTTPS, Let's Encrypt)
                                                         ├─ API (FastAPI)  ── Postgres, Redis, storage
                                                         ├─ 2 workers (Chromium)
                                                         └─ BugShop (demo target, internal only)
```

The dashboard is a static-friendly Next.js app on Vercel. Everything that runs browsers stays on
one server, because scans need long-running processes with Chromium (not serverless functions).

Pick one server:

| | Cost | Good for |
|---|---|---|
| [Oracle Cloud Always Free](#1a-oracle-cloud-free) | Free | A demo that stays online |
| [Google Cloud](#1b-google-cloud) | About $25/month, or trial credit | Being online today with one command |

## 1a. Oracle Cloud (free)

The [Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
allowance covers an ARM server with 2 cores and 12 GB of memory. Oracle can change it, and can take back
a free server that sits idle for a week, so keep a copy of `infra/deploy/.env`.

1. **Create the server.** Compute > Instances > Create instance. Image: **Ubuntu 24.04**. Shape: **Ampere,
   VM.Standard.A1.Flex, 2 OCPUs, 12 GB**. Give it a public IPv4 address and save the SSH key.
   "Out of host capacity" means the free servers are taken right now: try another availability domain, or later.
2. **Open the ports.** In the instance's subnet, open the security list and add an ingress rule: source
   `0.0.0.0/0`, protocol TCP, destination ports `80,443`. (`setup.sh` opens the firewall inside the server.)
3. **Connect:** `ssh -i your-key.key ubuntu@<server-ip>`
4. **Install.** Use the address Vercel gave your dashboard (section 2):

   ```bash
   git clone https://github.com/kushagra2304/GhostQA.git
   cd GhostQA/infra/deploy
   DASHBOARD_URL=https://ghostqa.vercel.app bash setup.sh
   ```

   The first build takes a while. The script ends by printing the API address, or what to check if the
   server cannot be reached.

If the repository is private, send your last commit from your own machine instead of `git clone`
(in Git Bash, from the repository root):

```bash
git archive --format=tar.gz HEAD | ssh -i your-key.key ubuntu@<server-ip> "mkdir -p GhostQA && tar -xzf - -C GhostQA"
```

**To update:** `git pull` (or send the commit again), then in `infra/deploy` run
`sudo docker compose -f docker-compose.prod.yml up -d --build`.

## 1b. Google Cloud

Needs: a Google Cloud project with billing (the free trial credit works) and `gcloud` signed in.

```bash
# from the repository root, in Git Bash / a Linux or macOS shell
PROJECT=my-gcp-project DASHBOARD_URL=https://ghostqa.vercel.app infra/deploy/gcp-create-vm.sh
```

This creates an `e2-medium` Debian VM (about $25/month) and opens ports 80/443. It then copies your
last commit to the VM over SSH (`gcp-upload.sh`, using `git archive`), so the repository can stay
private and the server needs no GitHub access. Uncommitted changes and your local `.env` are not
sent. Finally it runs `setup.sh` on the VM, which:

- installs Docker,
- writes `infra/deploy/.env` with fresh random secrets (database, storage, JWT, the key that encrypts
  test-account passwords, GitHub tokens and users' OpenRouter keys),
- opens the web ports if the server has its own firewall,
- starts `docker-compose.prod.yml` with `GHOSTQA_HOSTED=1` and the public demo on.

## The server's settings

The API address is `https://<ip-with-dashes>.sslip.io` (sslip.io maps the name to the IP, so Caddy
can get a real certificate without buying a domain). To use your own domain, point an A record at
the VM and set `API_DOMAIN=api.example.com` in `.env`, then `docker compose -f docker-compose.prod.yml up -d`.

Optional in `.env`: `WORKERS=3`, `GHOSTQA_DEMO_PER_HOUR`, and the AI keys below.

### Who pays for AI scans

Each user adds their own OpenRouter key in the dashboard (**Settings**). GhostQA checks it with
OpenRouter, stores it encrypted, and runs that user's AI scans on it, so their usage goes to their
own OpenRouter account. The free **Quick crawl** needs no key, and neither does the public demo.

| `.env` | Effect |
|---|---|
| nothing (default) | Users must add their own key for AI scans. |
| `OPENROUTER_API_KEY=sk-or-...` | The server's key, used for the demo if `GHOSTQA_DEMO_MODEL` is an AI model. |
| `GHOSTQA_SHARE_SERVER_KEY=1` | Users without a key of their own spend the server's key. Only for a private group you trust. |

Self-hosted (without `GHOSTQA_HOSTED=1`), the server's key is shared by default, so a single-user
setup keeps working with just `OPENROUTER_API_KEY` in `.env`.

Check: `curl https://<api>/health` → `{"status":"ok","database":"ok","redis":"ok"}`.

Any other Debian or Ubuntu server works the same way: clone, then `DASHBOARD_URL=... bash setup.sh`.

### Limits

A hosted server limits each user, so one person cannot take all the workers. Change these in `.env`,
then run `docker compose -f docker-compose.prod.yml up -d`. `0` means no limit.

| `.env` | Default | Effect |
|---|---|---|
| `GHOSTQA_ACTIVE_SCANS_PER_USER` | 1 | Scans a user can have queued or running at once. |
| `GHOSTQA_SCANS_PER_DAY` | 5 | Scans a user can start in 24 hours. |
| `GHOSTQA_MAX_STEPS` | 100 | Steps in one scan. |
| `GHOSTQA_SIGNUPS_PER_HOUR` | 5 | New accounts from one address. |
| `GHOSTQA_KEEP_FILES_DAYS` | 7 | Days to keep a finished scan's screenshots, video and network log. The report stays. |
| `WORKER_MEMORY` | 2g | Memory for each worker (one scan at a time). |

Wrong passwords are limited everywhere, self-hosted too: 10 per account and address, and 50 per
address, in 15 minutes. Demo scans go to the front of the queue.

## 2. The dashboard on Vercel

```bash
cd apps/web
vercel link                     # create the project (framework: Next.js, root: apps/web)
vercel env add NEXT_PUBLIC_API_URL production    # https://<api>.sslip.io
vercel deploy --prod
```

Or in the Vercel web UI: import the GitHub repository, set **Root Directory** to `apps/web`, and add
`NEXT_PUBLIC_API_URL`. Set `NEXT_PUBLIC_GITHUB_URL` too if the repository is public: the home page then links
to the code. Both are read when the dashboard is built, so redeploy after changing them. If the dashboard's final address differs from the `DASHBOARD_URL` given to the
server, update `DASHBOARD_URL` in the VM's `.env` (it is the allowed CORS origin and the link used in
GitHub issues) and restart the API.

## 3. Check the demo

The home page needs no server. Then open `https://<dashboard>/demo` and click **Run demo scan**. The scan starts within seconds: the
live view shows the browser's screen and the problems as they are found.

## Updating on Google Cloud

Commit your changes, then from the repository root:

```bash
RESTART=1 infra/deploy/gcp-upload.sh     # copies the last commit, rebuilds and restarts
```

Database migrations run automatically when the API starts.

## Safety on a public server

`GHOSTQA_HOSTED=1` turns off the localhost exemption, requires a verified domain for every scan, and
blocks the scan browser from private addresses. See [safety.md](safety.md#the-hosted-service-and-the-public-demo-phase-8).
For defence in depth, also block egress from the VM to `169.254.169.254` for the worker containers
if you do not need the metadata service.
