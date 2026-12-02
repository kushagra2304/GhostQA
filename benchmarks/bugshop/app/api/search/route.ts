import { isBugOn } from "@/lib/bugs";
import { serializeProduct } from "@/lib/serialize";
import { sleep } from "@/lib/session";
import { store } from "@/lib/store";

export async function GET(req: Request) {
  const q = (new URL(req.url).searchParams.get("q") ?? "").trim().toLowerCase();
  // BUG-20: with the bug on, every search takes about 6 seconds.
  if (isBugOn("search_slow")) await sleep(6000);
  const results = q
    ? store.products
        .filter((p) => `${p.name} ${p.description} ${p.category}`.toLowerCase().includes(q))
        .map(serializeProduct)
    : [];
  return Response.json({ query: q, results });
}
