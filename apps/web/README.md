# GhostQA dashboard

Next.js (App Router) + TypeScript + Tailwind + shadcn/ui (Base UI). Talks to the
API in `apps/api` from the browser; the API address comes from
`NEXT_PUBLIC_API_URL` (default `http://localhost:8100`).

```bash
npm install
npm run dev        # http://localhost:3200
```

Pages: sign in / sign up, projects, project (start a scan, test accounts, scan
history), scan (live view while running, report when finished), finding detail.
The live view uses the API's WebSocket (`/runs/{id}/live`); screenshots and the
run video load through short-lived signed links from the API.

`python infra/dashboard_walkthrough.py --out <dir>` walks the whole flow as a new
user and records a video.
