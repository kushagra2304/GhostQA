import { currentUser } from "@/lib/session";
import { publicUser } from "@/lib/store";

// Returns 200 with user: null when logged out, so a logged-out visitor does
// not produce a failed request on every page.
export async function GET() {
  const user = await currentUser();
  return Response.json({ user: user ? publicUser(user) : null });
}
