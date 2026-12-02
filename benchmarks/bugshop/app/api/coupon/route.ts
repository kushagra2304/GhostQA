import { COUPONS } from "@/lib/coupons";

export async function POST(req: Request) {
  const body = await req.json().catch(() => ({}));
  const code = String(body.code ?? "").trim().toUpperCase();
  const percent = COUPONS[code];
  if (!percent) return Response.json({ error: "This coupon code is not valid." }, { status: 400 });
  return Response.json({ code, percent });
}
