// Typed client for the GhostQA API (apps/api). The login token lives in localStorage.

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8100").replace(/\/$/, "");
const TOKEN_KEY = "ghostqa_token";

export type User = {
  id: string;
  email: string;
  name: string;
  created_at: string;
  openrouter_key_hint: string | null; // your own OpenRouter key, e.g. "sk-or-v1-…a1b2" (the key itself never comes back)
  server_key_available: boolean; // AI scans work without a key of your own
};
export type Project = {
  id: string;
  name: string;
  base_url: string;
  verified: boolean;
  security_allowed: boolean;
  created_at: string;
  github_repo: string | null;
  github_connected: boolean;
  github_repo_private: boolean | null;
};
export type GitHubIssue = {
  repo: string;
  title: string;
  body: string;
  prefill_url: string;
  can_create: boolean;
  warning: string | null;
};
export type DemoInfo = { enabled: boolean; target: string | null; model: string | null; max_steps: number | null };
export type Verification = {
  verified: boolean;
  verified_at: string | null;
  local_target: boolean;
  security_allowed: boolean;
  dns_name: string | null;
  dns_value: string | null;
  file_url: string | null;
  file_content: string | null;
};
export type Credential = { id: string; label: string; username: string; created_at: string };
export type RunStatus = "queued" | "running" | "done" | "failed" | "stopped";
export type Run = {
  id: string;
  project_id: string;
  mode: string;
  status: RunStatus;
  model: string;
  max_steps: number;
  max_cost_usd: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  pages_visited: number;
  steps_taken: number;
  findings_count: number;
  llm_cost_usd: number;
  stop_reason: string | null;
  error: string | null;
  worker_id: string | null;
  stop_requested: boolean;
  retry_of: string | null;
  files_deleted_at: string | null; // screenshots and video are deleted after a while; the report stays
  notes: string[] | null;
};
export type Step = {
  index: number;
  action: string;
  target: string | null;
  url: string;
  screenshot_key: string | null;
  screenshot_url: string | null;
  llm_reasoning: string | null;
  outcome: string | null;
  duration_ms: number;
};
export type Severity = "critical" | "high" | "medium" | "low";
export type FindingStatus = "open" | "dismissed" | "filed";
export type Finding = {
  id: string;
  run_id: string;
  ref: string;
  type: string;
  category: string;
  severity: Severity;
  title: string;
  description: string;
  page: string;
  details: Record<string, unknown>;
  evidence_step_ids: number[];
  evidence_urls: string[];
  repro_steps: string[];
  fix_suggestion: string;
  status: FindingStatus;
  github_issue_url: string | null;
  created_at: string;
};
export type RunFiles = {
  video: string | null;
  network_har: string | null;
  findings_json: string | null;
  findings_md: string | null;
  run_json: string | null;
};

// Events pushed over the live WebSocket (see apps/api/ghostqa_api/live.py).
export type LiveEvent =
  | { type: "status"; status: RunStatus; at?: string; error?: string | null; final?: boolean; worker?: string }
  | {
      type: "step";
      at: string;
      index: number;
      url: string;
      action: { action: string; reason?: string; text?: string | null; url?: string | null; flow?: string };
      element: string | null;
      outcome: string;
      screenshot_url?: string | null;
      cost_usd: number;
    }
  | { type: "finding"; at: string; title: string; step: number }
  | { type: "ping" };

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export function getToken(): string | null {
  return typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null) {
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
}

/** True when signed in with the public demo's read-only token. */
export function isDemoSession(): boolean {
  const token = getToken();
  if (!token) return false;
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return payload.scope === "demo";
  } catch {
    return false;
  }
}

/** Absolute URL for a path the API returned (signed file links are relative). */
export function apiUrl(path: string): string {
  return path.startsWith("http") ? path : `${API_URL}${path}`;
}

export function liveUrl(runId: string): string {
  return `${API_URL.replace(/^http/, "ws")}/runs/${runId}/live?token=${encodeURIComponent(getToken() ?? "")}`;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  let res: Response;
  try {
    res = await fetch(apiUrl(path), { ...init, headers, body });
  } catch {
    throw new ApiError(0, `Cannot reach the GhostQA API at ${API_URL}. Is it running?`);
  }
  if (res.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("ghostqa:logout"));
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d: { msg: string }) => d.msg.replace(/^Value error, /, "")).join("; ")
      : data.detail;
    throw new ApiError(res.status, detail || `Request failed (${res.status})`);
  }
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("json") ? await res.json() : await res.text()) as T;
}

/** Download a file that needs the login header (e.g. the Markdown report). */
export async function download(path: string, filename: string) {
  const res = await fetch(apiUrl(path), { headers: { Authorization: `Bearer ${getToken()}` } });
  if (!res.ok) throw new ApiError(res.status, "Download failed");
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}
