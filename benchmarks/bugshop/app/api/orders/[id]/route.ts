import { currentUser, unauthorized } from "@/lib/session";
import { store } from "@/lib/store";

export async function GET(_req: Request, ctx: RouteContext<"/api/orders/[id]">) {
  const user = await currentUser();
  if (!user) return unauthorized();
  const { id } = await ctx.params;
  const order = store.orders.find((o) => o.id === Number(id) && o.userId === user.id);
  if (!order) return Response.json({ error: "Order not found." }, { status: 404 });
  return Response.json({ order });
}
