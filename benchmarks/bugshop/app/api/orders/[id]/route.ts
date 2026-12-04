import { isBugOn } from "@/lib/bugs";
import { currentUser, unauthorized } from "@/lib/session";
import { store } from "@/lib/store";

export async function GET(_req: Request, ctx: RouteContext<"/api/orders/[id]">) {
  const user = await currentUser();
  if (!user) return unauthorized();
  const { id } = await ctx.params;
  // SEC-08: with the bug on, any logged-in user can read any order by its id (IDOR).
  const anyOwner = isBugOn("idor_orders");
  const order = store.orders.find((o) => o.id === Number(id) && (anyOwner || o.userId === user.id));
  if (!order) return Response.json({ error: "Order not found." }, { status: 404 });
  return Response.json({ order });
}
