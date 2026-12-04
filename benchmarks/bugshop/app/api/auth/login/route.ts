import { isBugOn } from "@/lib/bugs";
import { startSession } from "@/lib/session";
import { publicUser, store, verifyPassword } from "@/lib/store";

// Clean BugShop: after 5 wrong passwords for one email within a minute, further attempts get 429.
const MAX_FAILURES = 5;
const WINDOW_MS = 60_000;
const g = globalThis as unknown as { __bugshopLoginFailures?: Map<string, number[]> };
const failures = (g.__bugshopLoginFailures ??= new Map());

export async function POST(req: Request) {
  const body = await req.json().catch(() => ({}));
  const email = String(body.email ?? "").trim().toLowerCase();
  const password = String(body.password ?? "");
  // SEC-10: with the bug on, wrong passwords can be tried without limit (brute force).
  const limited = !isBugOn("login_no_rate_limit");
  const now = Date.now();
  const recent = (failures.get(email) ?? []).filter((t: number) => now - t < WINDOW_MS);
  if (limited && recent.length >= MAX_FAILURES) {
    return Response.json(
      { error: "Too many attempts. Try again in a minute." },
      { status: 429, headers: { "Retry-After": "60" } },
    );
  }
  const user = store.users.find((u) => u.email === email);
  if (!user || !verifyPassword(password, user.passwordHash)) {
    failures.set(email, [...recent, now]);
    return Response.json({ error: "Incorrect email or password." }, { status: 401 });
  }
  failures.delete(email);
  await startSession(user.id);
  return Response.json({ user: publicUser(user) });
}
