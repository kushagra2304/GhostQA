// Plain-language wording for the dashboard, so the report reads well for non-developers.

import type { RunStatus, Severity } from "./api";

export const DETECTOR_LABELS: Record<string, { label: string; explain: string }> = {
  console_error: { label: "JavaScript error", explain: "The page's code hit an error. Parts of the page may not work." },
  failed_request: { label: "Server request failed", explain: "The page asked the server for data and got an error back." },
  broken_link: { label: "Broken link", explain: "A link leads to a page that does not exist or shows an error." },
  broken_image: { label: "Broken image", explain: "An image does not load; visitors see an empty box." },
  dead_button: { label: "Button does nothing", explain: "Clicking this button has no visible effect at all." },
  page_crash: { label: "Page crashed or froze", explain: "The page showed an error screen, went blank, or never finished loading." },
  form_problem: { label: "Form problem", explain: "A form accepts bad input or rejects good input." },
  mobile_layout: { label: "Breaks on phones", explain: "On a phone-sized screen the page is wider than the screen." },
  slow_page: { label: "Slow page", explain: "Something took more than 5 seconds; visitors may give up." },
  // Security mode
  missing_csp: { label: "No Content-Security-Policy", explain: "Injected scripts would run with full access to the page." },
  clickjacking: { label: "Can be framed (clickjacking)", explain: "Other sites can embed this one and trick users into clicks." },
  missing_nosniff: { label: "No nosniff header", explain: "Browsers may run uploaded files as scripts." },
  missing_hsts: { label: "No HSTS", explain: "Visits can be downgraded to unencrypted HTTP." },
  insecure_cookie: { label: "Unsafe session cookie", explain: "The login cookie is missing protection flags." },
  leaked_secret: { label: "Secret key exposed", explain: "A private key is in a file every visitor downloads." },
  vulnerable_library: { label: "Vulnerable library", explain: "A library version with publicly known security holes." },
  insecure_form: { label: "Form sends data unencrypted", explain: "What people type travels over plain HTTP." },
  mixed_content: { label: "Mixed content", explain: "A secure page loads files over plain HTTP." },
  site_not_https: { label: "No HTTPS", explain: "The whole site is unencrypted." },
  idor: { label: "Broken access control", explain: "One user can read another user's private data by changing an id." },
  exposed_file: { label: "Exposed file", explain: "A private file is downloadable by anyone." },
  no_rate_limit: { label: "No login rate limit", explain: "Passwords can be guessed without limit." },
  cors_misconfig: { label: "Unsafe CORS", explain: "Other websites can read users' data through the API." },
};

export const STACK_LABELS: Record<string, string> = {
  nextjs: "Next.js",
  express: "Express",
  django_fastapi: "Django / FastAPI",
  nginx: "Nginx",
};

export const SEVERITY: Record<Severity, { label: string; explain: string; className: string; order: number }> = {
  critical: {
    label: "Critical",
    explain: "Blocks users from finishing an important task. Fix first.",
    className: "bg-bug text-white",
    order: 0,
  },
  high: { label: "High", explain: "A serious problem many users will hit.", className: "bg-orange-700 text-white", order: 1 },
  medium: { label: "Medium", explain: "Annoying or confusing, but users can work around it.", className: "bg-warning-soft text-warning-ink", order: 2 },
  low: { label: "Low", explain: "Minor; fix when convenient.", className: "bg-secondary text-secondary-foreground", order: 3 },
};

// The same levels, explained for security findings.
export const SECURITY_SEVERITY: Record<Severity, string> = {
  critical: "Attackers can read or change other people's data. Fix first.",
  high: "A serious weakness that is easy to exploit.",
  medium: "Makes attacks easier or more damaging.",
  low: "Hardening; fix when convenient.",
};

export const STATUS: Record<RunStatus, { label: string; className: string }> = {
  queued: { label: "Waiting to start", className: "bg-muted text-muted-foreground" },
  running: { label: "Scanning", className: "bg-info-soft text-info-ink" },
  done: { label: "Finished", className: "bg-success-soft text-success-ink" },
  failed: { label: "Failed", className: "bg-bug-soft text-bug-ink" },
  stopped: { label: "Stopped", className: "bg-secondary text-secondary-foreground" },
};

export const MODELS = [
  {
    value: "nvidia/nemotron-3.5-super-vl:free",
    label: "AI explorer (free NVIDIA model)",
    explain: "Reads each page, fills in forms and tries real user flows. Free, but limited per day.",
  },
  {
    value: "crawler",
    label: "Quick crawl (no AI)",
    explain: "Opens every link it can find. Instant and free, but cannot log in or fill forms.",
  },
  {
    value: "google/gemini-3.1-flash-lite",
    label: "AI explorer (Gemini Flash Lite, paid)",
    explain: "Same as the free explorer with a faster paid model, about $0.15 per 100 steps.",
  },
];

export function detectorLabel(type: string) {
  return DETECTOR_LABELS[type]?.label ?? type.replace(/_/g, " ");
}

export function timeAgo(iso: string | null): string {
  if (!iso) return "";
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

export function duration(start: string | null, end: string | null): string {
  if (!start) return "-";
  const ms = (end ? new Date(end) : new Date()).getTime() - new Date(start).getTime();
  const s = Math.max(0, Math.round(ms / 1000));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

export function money(usd: number): string {
  return usd === 0 ? "$0 (free)" : `$${usd.toFixed(usd < 0.01 ? 4 : 2)}`;
}
