import { randomBytes } from "node:crypto";
import { cookies } from "next/headers";
import { isBugOn } from "./bugs";
import { store, type User } from "./store";

const COOKIE = "bugshop_session";

export async function currentUser(): Promise<User | null> {
  const token = (await cookies()).get(COOKIE)?.value;
  if (!token) return null;
  const userId = store.sessions.get(token);
  return store.users.find((u) => u.id === userId) ?? null;
}

export async function startSession(userId: number) {
  const token = randomBytes(24).toString("hex");
  store.sessions.set(token, userId);
  (await cookies()).set(COOKIE, token, {
    // SEC-04: with the bug on, page scripts can read the session cookie (an XSS could steal it).
    httpOnly: !isBugOn("session_cookie_js_readable"),
    sameSite: "lax",
    path: "/",
    maxAge: 60 * 60 * 24 * 7,
  });
}

export async function endSession() {
  const jar = await cookies();
  const token = jar.get(COOKIE)?.value;
  if (token) store.sessions.delete(token);
  jar.delete(COOKIE);
}

export function unauthorized() {
  return Response.json({ error: "Please log in first." }, { status: 401 });
}

export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
