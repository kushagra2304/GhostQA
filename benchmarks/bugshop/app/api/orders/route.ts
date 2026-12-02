import { COUPONS } from "@/lib/coupons";
import { currentUser, unauthorized } from "@/lib/session";
import { store, type ShippingAddress } from "@/lib/store";

export async function GET() {
  const user = await currentUser();
  if (!user) return unauthorized();
  const orders = store.orders.filter((o) => o.userId === user.id).sort((a, b) => b.id - a.id);
  return Response.json({ orders });
}

export async function POST(req: Request) {
  const user = await currentUser();
  if (!user) return unauthorized();
  const body = await req.json().catch(() => ({}));
  const s = body.shipping ?? {};
  const shipping: ShippingAddress = {
    fullName: String(s.fullName ?? "").trim(),
    address: String(s.address ?? "").trim(),
    city: String(s.city ?? "").trim(),
    postalCode: String(s.postalCode ?? "").trim(),
  };
  if (!shipping.fullName || !shipping.address || !shipping.city || !shipping.postalCode) {
    return Response.json({ error: "Please fill in every shipping field." }, { status: 400 });
  }
  const cart = store.carts.get(user.id) ?? [];
  if (cart.length === 0) return Response.json({ error: "Your cart is empty." }, { status: 400 });

  const items = cart.flatMap((i) => {
    const p = store.products.find((p) => p.id === i.productId);
    return p ? [{ productId: p.id, name: p.name, price: p.price, quantity: i.quantity }] : [];
  });
  const subtotal = items.reduce((sum, i) => sum + i.price * i.quantity, 0);
  const percent = COUPONS[String(body.coupon ?? "").toUpperCase()] ?? 0;
  const order = {
    id: store.nextOrderId++,
    userId: user.id,
    items,
    total: Math.round(subtotal * (1 - percent / 100)),
    shipping,
    status: "processing" as const,
    createdAt: new Date().toISOString(),
  };
  store.orders.push(order);
  store.carts.set(user.id, []);
  return Response.json({ order }, { status: 201 });
}
