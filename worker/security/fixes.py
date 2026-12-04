"""Why each security finding matters, and how to fix it on common stacks (plan Part 4.2)."""

from __future__ import annotations

STACKS = ("nextjs", "express", "django_fastapi", "nginx")
STACK_LABELS = {"nextjs": "Next.js", "express": "Express", "django_fastapi": "Django / FastAPI", "nginx": "Nginx"}

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "frame-ancestors 'none'"
)

FIXES: dict[str, dict[str, str]] = {
    "missing_csp": {
        "why": "Without a Content-Security-Policy, any script an attacker manages to inject (XSS) runs with full "
        "access to the page and the user's session. CSP tells the browser which scripts are allowed.",
        "nextjs": f"""// next.config.ts
async headers() {{
  return [{{ source: "/(.*)", headers: [
    {{ key: "Content-Security-Policy", value: "{CSP}" }},
  ] }}];
}}""",
        "express": """import helmet from "helmet";
app.use(helmet.contentSecurityPolicy({
  directives: { defaultSrc: ["'self'"], scriptSrc: ["'self'"], frameAncestors: ["'none'"] },
}));""",
        "django_fastapi": f"""# Django: pip install django-csp, then in settings.py
CONTENT_SECURITY_POLICY = {{"DIRECTIVES": {{"default-src": ["'self'"], "frame-ancestors": ["'none'"]}}}}
# FastAPI: add the header in a middleware
response.headers["Content-Security-Policy"] = "{CSP}\"""",
        "nginx": f"""add_header Content-Security-Policy "{CSP}" always;""",
    },
    "clickjacking": {
        "why": "Any website can load this site inside an invisible frame and trick users into clicking buttons "
        "on it (clickjacking), e.g. 'Delete account' or 'Confirm payment'.",
        "nextjs": """// next.config.ts -> headers()
{ key: "X-Frame-Options", value: "DENY" },
{ key: "Content-Security-Policy", value: "frame-ancestors 'none'" },""",
        "express": """import helmet from "helmet";
app.use(helmet.frameguard({ action: "deny" }));""",
        "django_fastapi": """# Django settings.py (with XFrameOptionsMiddleware enabled)
X_FRAME_OPTIONS = "DENY"
# FastAPI middleware
response.headers["X-Frame-Options"] = "DENY\"""",
        "nginx": """add_header X-Frame-Options "DENY" always;""",
    },
    "missing_nosniff": {
        "why": "Browsers may guess ('sniff') the type of a file and run an uploaded text file as a script. "
        "The nosniff header turns guessing off.",
        "nextjs": """// next.config.ts -> headers()
{ key: "X-Content-Type-Options", value: "nosniff" },""",
        "express": """import helmet from "helmet";
app.use(helmet.noSniff());""",
        "django_fastapi": """# Django settings.py
SECURE_CONTENT_TYPE_NOSNIFF = True
# FastAPI middleware
response.headers["X-Content-Type-Options"] = "nosniff\"""",
        "nginx": """add_header X-Content-Type-Options "nosniff" always;""",
    },
    "missing_hsts": {
        "why": "Without HSTS, the first visit can be downgraded to plain HTTP on a hostile network (public Wi-Fi), "
        "exposing logins and cookies.",
        "nextjs": """// next.config.ts -> headers()
{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" },""",
        "express": """import helmet from "helmet";
app.use(helmet.hsts({ maxAge: 63072000, includeSubDomains: true, preload: true }));""",
        "django_fastapi": """# Django settings.py
SECURE_HSTS_SECONDS = 63072000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# FastAPI middleware
response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains\"""",
        "nginx": """add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload" always;""",
    },
    "insecure_cookie": {
        "why": "A session cookie without HttpOnly can be read by JavaScript, so one XSS bug lets an attacker steal "
        "logged-in sessions. Without SameSite it is also sent on cross-site requests (CSRF); without Secure it "
        "can travel over plain HTTP.",
        "nextjs": """// Route handler / server action
(await cookies()).set("session", token, {
  httpOnly: true, secure: true, sameSite: "lax", path: "/",
});""",
        "express": """res.cookie("session", token, { httpOnly: true, secure: true, sameSite: "lax" });
// or with express-session: cookie: { httpOnly: true, secure: true, sameSite: "lax" }""",
        "django_fastapi": """# Django settings.py
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_SAMESITE = "Lax"
# FastAPI
response.set_cookie("session", token, httponly=True, secure=True, samesite="lax")""",
        "nginx": """# Fix it in the application; as a stopgap on a proxy you control:
proxy_cookie_flags ~ httponly secure samesite=lax;""",
    },
    "leaked_secret": {
        "why": "Anything in a JavaScript file is public: every visitor downloads it. A secret key there lets anyone "
        "act as your server (charge cards, read data, run up bills). Rotate the key now, then move it server-side.",
        "nextjs": """// 1. Revoke/rotate the key in the provider's dashboard.
// 2. Keep it server-only: no NEXT_PUBLIC_ prefix, read it in a route handler or server action.
const stripe = new Stripe(process.env.STRIPE_SECRET_KEY!); // server code only""",
        "express": """// 1. Rotate the key. 2. Read it from the environment on the server, never send it to the client.
const stripe = require("stripe")(process.env.STRIPE_SECRET_KEY);""",
        "django_fastapi": """# 1. Rotate the key. 2. Keep it in server settings/env; expose only a server endpoint.
STRIPE_SECRET_KEY = os.environ["STRIPE_SECRET_KEY"]""",
        "nginx": """# Not a server-config fix: rotate the key and remove it from the static/JS files Nginx serves.""",
    },
    "vulnerable_library": {
        "why": "This library version has publicly known vulnerabilities, and attackers scan for exactly these "
        "versions. Upgrading is usually the whole fix.",
        "nextjs": """npm install <library>@latest   # then rebuild and redeploy
npm audit                          # finds other vulnerable dependencies""",
        "express": """npm install <library>@latest
npm audit fix""",
        "django_fastapi": """# Frontend asset: update the file you serve (or the npm package your build bundles),
# e.g. replace static/js/<library>-<old>.js with the current release.""",
        "nginx": """# Replace the outdated file Nginx serves (e.g. /vendor/<library>-<old>.js) with the current release,
# or load it from a package manager build step instead of a copied file.""",
    },
    "insecure_form": {
        "why": "This form sends what people type over plain HTTP, so anyone on the same network (or along the way) "
        "can read and change it. It also sends it to another site.",
        "nextjs": """<form action="/api/subscribe" method="post">  {/* same site, HTTPS */}
// or post to the partner over https:// only""",
        "express": """<form action="/subscribe" method="post">   <!-- handle it on your server over HTTPS -->""",
        "django_fastapi": """<form action="{% url 'subscribe' %}" method="post">  <!-- same site, HTTPS -->""",
        "nginx": """# Serve the site over HTTPS and redirect HTTP:
server { listen 80; return 301 https://$host$request_uri; }""",
    },
    "mixed_content": {
        "why": "An HTTPS page loads something over plain HTTP. That file can be read or replaced in transit, "
        "and browsers block or warn about it.",
        "nextjs": """// Use https:// (or same-site paths) for every script, image and API URL.
// next.config.ts -> headers(): { key: "Content-Security-Policy", value: "upgrade-insecure-requests" }""",
        "express": """app.use(helmet.contentSecurityPolicy({ directives: { upgradeInsecureRequests: [] } }));""",
        "django_fastapi": """# Reference assets with https:// or relative URLs; add CSP upgrade-insecure-requests.""",
        "nginx": """add_header Content-Security-Policy "upgrade-insecure-requests" always;""",
    },
    "site_not_https": {
        "why": "The site is served over plain HTTP: logins, cookies and personal data travel unencrypted.",
        "nextjs": """// Deploy behind HTTPS (Vercel and most hosts do this by default) and redirect HTTP to HTTPS.""",
        "express": """app.use((req, res, next) =>
  req.secure ? next() : res.redirect(301, "https://" + req.headers.host + req.url));""",
        "django_fastapi": """# Django settings.py
SECURE_SSL_REDIRECT = True
# FastAPI
from fastapi.middleware.httpsredirect import HTTPSRedirectMiddleware
app.add_middleware(HTTPSRedirectMiddleware)""",
        "nginx": """server { listen 80; server_name example.com; return 301 https://$host$request_uri; }""",
    },
    # --- active checks (Phase 7) ---
    "idor": {
        "why": "Broken access control is #1 in the OWASP Top 10. The server checks that someone is logged in, "
        "but not that the object they ask for is theirs, so changing an id in the URL reveals other customers' "
        "orders, addresses or invoices. Scanners rarely find it because it takes two real accounts.",
        "nextjs": """// app/api/orders/[id]/route.ts: look the object up by id AND owner
const order = await db.order.findFirst({ where: { id, userId: session.user.id } });
if (!order) return Response.json({ error: "Not found" }, { status: 404 });  // 404, not 403: don't confirm it exists""",
        "express": """app.get("/api/orders/:id", requireLogin, async (req, res) => {
  const order = await Order.findOne({ _id: req.params.id, userId: req.user.id });
  if (!order) return res.status(404).json({ error: "Not found" });
  res.json({ order });
});""",
        "django_fastapi": """# Django: scope the queryset to the user
order = get_object_or_404(Order, pk=pk, user=request.user)
# FastAPI
order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
if order is None:
    raise HTTPException(status_code=404)""",
        "nginx": """# Not fixable in Nginx: the ownership check belongs in the application code that loads the object.
# Use the tab for your backend framework.""",
    },
    "exposed_file": {
        "why": "Files like .env, database dumps or the .git folder hold passwords, API keys and source code. "
        "Bots scan every site for these paths within hours of it going online.",
        "nextjs": """// Keep secrets out of public/ (everything in it is served as-is) and out of the build output.
// Remove the file from the server, rotate every key it contained, and block dotfiles:
// proxy.ts
if (/^\\/\\.(env|git)/.test(req.nextUrl.pathname)) return new Response("Not found", { status: 404 });""",
        "express": """// Serve only a dedicated folder, never the project root, and refuse dotfiles
app.use(express.static("public", { dotfiles: "deny" }));
// Then delete the exposed file and rotate any secret it contained.""",
        "django_fastapi": """# Serve static files only from STATIC_ROOT or a dedicated folder, never the project root.
# FastAPI: app.mount("/static", StaticFiles(directory="static"))  -- not directory="."
# Then delete the exposed file and rotate any secret it contained.""",
        "nginx": """location ~ /\\.(?!well-known) { deny all; }          # .env, .git, .DS_Store ...
location ~* \\.(sql|bak|zip|tar\\.gz)$ { deny all; }
autoindex off;                                         # no directory listings""",
    },
    "no_rate_limit": {
        "why": "Without a limit on failed logins, an attacker can try thousands of common passwords against "
        "an account (credential stuffing / brute force) as fast as the server answers.",
        "nextjs": """// app/api/auth/login/route.ts, e.g. with @upstash/ratelimit
const limiter = new Ratelimit({ redis, limiter: Ratelimit.slidingWindow(5, "1 m") });
const { success } = await limiter.limit(`login:${email}:${ip}`);
if (!success) return Response.json({ error: "Too many attempts" }, { status: 429 });""",
        "express": """import rateLimit from "express-rate-limit";
app.post("/api/login", rateLimit({ windowMs: 60_000, limit: 5, skipSuccessfulRequests: true }), login);""",
        "django_fastapi": """# Django: pip install django-axes (locks out after N failures)
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = 1  # hours
# FastAPI: pip install slowapi
@limiter.limit("5/minute")
async def login(request: Request): ...""",
        "nginx": """limit_req_zone $binary_remote_addr zone=login:10m rate=5r/m;
location = /api/auth/login { limit_req zone=login burst=3 nodelay; proxy_pass http://app; }""",
    },
    "cors_misconfig": {
        "why": "Reflecting any Origin together with Access-Control-Allow-Credentials lets any website make "
        "requests with your users' cookies and read the answers: their profile, orders or tokens.",
        "nextjs": """// Allow only your own front-end origins, never echo the request's Origin
const ALLOWED = new Set(["https://app.example.com"]);
const origin = req.headers.get("origin");
if (origin && ALLOWED.has(origin)) {
  res.headers.set("Access-Control-Allow-Origin", origin);
  res.headers.set("Access-Control-Allow-Credentials", "true");
  res.headers.set("Vary", "Origin");
}""",
        "express": """import cors from "cors";
app.use(cors({ origin: ["https://app.example.com"], credentials: true }));  // not origin: true""",
        "django_fastapi": """# Django (django-cors-headers)
CORS_ALLOWED_ORIGINS = ["https://app.example.com"]   # not CORS_ALLOW_ALL_ORIGINS with credentials
# FastAPI
app.add_middleware(CORSMiddleware, allow_origins=["https://app.example.com"], allow_credentials=True)""",
        "nginx": """map $http_origin $cors_origin { default ""; "https://app.example.com" $http_origin; }
add_header Access-Control-Allow-Origin $cors_origin always;
add_header Access-Control-Allow-Credentials true always;""",
    },
}


def fixes_for(kind: str) -> dict[str, str]:
    entry = FIXES.get(kind, {})
    return {stack: entry[stack] for stack in STACKS if stack in entry}


def why(kind: str) -> str:
    return FIXES.get(kind, {}).get("why", "")
