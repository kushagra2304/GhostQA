import { connection } from "next/server";
import { serializeProduct } from "@/lib/serialize";
import { store } from "@/lib/store";

export async function GET() {
  await connection(); // read bug flags per request, not at build time
  const products = store.products.filter((p) => p.onSale).slice(0, 3).map(serializeProduct);
  return Response.json({ products });
}
