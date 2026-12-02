import { isBugOn } from "@/lib/bugs";
import { REVIEWS } from "@/lib/store";

export async function GET(_req: Request, ctx: RouteContext<"/api/products/[id]/reviews">) {
  const { id } = await ctx.params;
  // BUG-05: with the bug on, the reviews endpoint always fails with a 500.
  if (isBugOn("reviews_api_500")) {
    return Response.json({ error: "Internal Server Error" }, { status: 500 });
  }
  return Response.json({ reviews: REVIEWS[Number(id)] ?? [] });
}
