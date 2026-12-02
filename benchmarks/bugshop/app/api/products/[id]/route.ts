import { serializeProduct } from "@/lib/serialize";
import { store } from "@/lib/store";

export async function GET(_req: Request, ctx: RouteContext<"/api/products/[id]">) {
  const { id } = await ctx.params;
  const product = store.products.find((p) => p.id === Number(id));
  if (!product) return Response.json({ error: "Product not found." }, { status: 404 });
  return Response.json({ product: serializeProduct(product) });
}
