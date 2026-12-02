import { serializeProduct } from "@/lib/serialize";
import { store } from "@/lib/store";

export async function GET(req: Request) {
  const params = new URL(req.url).searchParams;
  const category = params.get("category");
  const sale = params.get("sale") === "1";
  const products = store.products
    .filter((p) => !category || p.category === category)
    .filter((p) => !sale || p.onSale)
    .map(serializeProduct);
  return Response.json({ products });
}
