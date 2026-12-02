import { EMAIL_RE } from "@/lib/session";
import { store } from "@/lib/store";

export async function POST(req: Request) {
  const body = await req.json().catch(() => ({}));
  const email = String(body.email ?? "").trim().toLowerCase();
  if (!EMAIL_RE.test(email)) {
    return Response.json({ error: "Please enter a valid email address." }, { status: 400 });
  }
  store.newsletter.add(email);
  return Response.json({ ok: true });
}
