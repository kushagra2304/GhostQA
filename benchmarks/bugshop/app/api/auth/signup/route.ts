import { isBugOn } from "@/lib/bugs";
import { EMAIL_RE, startSession } from "@/lib/session";
import { hashPassword, publicUser, store } from "@/lib/store";

export async function POST(req: Request) {
  const body = await req.json().catch(() => ({}));
  const name = String(body.name ?? "").trim();
  const email = String(body.email ?? "").trim().toLowerCase();
  const password = String(body.password ?? "");

  if (!name) return Response.json({ error: "Name is required." }, { status: 400 });
  if (!email) return Response.json({ error: "Email is required." }, { status: 400 });
  // BUG-15: with the bug on, the server skips email validation, so "abc" is accepted.
  if (!isBugOn("signup_invalid_email") && !EMAIL_RE.test(email)) {
    return Response.json({ error: "Please enter a valid email address." }, { status: 400 });
  }
  if (password.length < 8) {
    return Response.json({ error: "Password must be at least 8 characters." }, { status: 400 });
  }
  if (store.users.some((u) => u.email === email)) {
    return Response.json({ error: "An account with this email already exists." }, { status: 409 });
  }

  const user = { id: store.nextUserId++, email, name, phone: "", passwordHash: hashPassword(password) };
  store.users.push(user);
  await startSession(user.id);
  return Response.json({ user: publicUser(user) }, { status: 201 });
}
