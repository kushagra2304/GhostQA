import { isBugOn } from "@/lib/bugs";
import { currentUser, unauthorized } from "@/lib/session";
import { publicUser } from "@/lib/store";

export async function GET() {
  const user = await currentUser();
  if (!user) return unauthorized();
  return Response.json({ user: publicUser(user) });
}

export async function PUT(req: Request) {
  const user = await currentUser();
  if (!user) return unauthorized();
  // BUG-03: with the bug on, saving the profile always fails with a 500.
  if (isBugOn("profile_save_500")) {
    return Response.json({ error: "Internal Server Error" }, { status: 500 });
  }
  const body = await req.json().catch(() => ({}));
  const name = String(body.name ?? "").trim();
  if (!name) return Response.json({ error: "Name cannot be empty." }, { status: 400 });
  user.name = name;
  user.phone = String(body.phone ?? "").trim();
  return Response.json({ user: publicUser(user) });
}
