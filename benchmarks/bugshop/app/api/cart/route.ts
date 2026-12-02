import { isBugOn } from "@/lib/bugs";
import { serializeProduct } from "@/lib/serialize";
import { currentUser, unauthorized } from "@/lib/session";
import { store } from "@/lib/store";

function cartResponse(userId: number) {
  const items = (store.carts.get(userId) ?? []).flatMap((item) => {
    const product = store.products.find((p) => p.id === item.productId);
    return product ? [{ product: serializeProduct(product), quantity: item.quantity }] : [];
  });
  const subtotal = items.reduce((sum, i) => sum + i.product.price * i.quantity, 0);
  return Response.json({ items, subtotal });
}

/** Clean behaviour: quantity is a whole number from 1 to 10. */
function validQuantity(q: unknown): number | null {
  const n = Number(q);
  if (!Number.isInteger(n)) return null;
  // BUG-17: with the bug on, any non-zero integer is accepted, including negatives.
  if (isBugOn("cart_negative_quantity")) return n === 0 ? null : n;
  return n >= 1 && n <= 10 ? n : null;
}

const BAD_QUANTITY = () =>
  Response.json({ error: "Quantity must be between 1 and 10." }, { status: 400 });

export async function GET() {
  const user = await currentUser();
  if (!user) return unauthorized();
  return cartResponse(user.id);
}

export async function POST(req: Request) {
  const user = await currentUser();
  if (!user) return unauthorized();
  const body = await req.json().catch(() => ({}));
  const productId = Number(body.productId);
  if (!store.products.some((p) => p.id === productId)) {
    return Response.json({ error: "Product not found." }, { status: 404 });
  }
  const quantity = validQuantity(body.quantity ?? 1);
  if (quantity === null) return BAD_QUANTITY();
  const cart = store.carts.get(user.id) ?? [];
  const existing = cart.find((i) => i.productId === productId);
  if (existing) existing.quantity = Math.min(existing.quantity + quantity, 10);
  else cart.push({ productId, quantity });
  store.carts.set(user.id, cart);
  return cartResponse(user.id);
}

export async function PATCH(req: Request) {
  const user = await currentUser();
  if (!user) return unauthorized();
  const body = await req.json().catch(() => ({}));
  const quantity = validQuantity(body.quantity);
  if (quantity === null) return BAD_QUANTITY();
  const item = (store.carts.get(user.id) ?? []).find((i) => i.productId === Number(body.productId));
  if (!item) return Response.json({ error: "Item not in cart." }, { status: 404 });
  item.quantity = quantity;
  return cartResponse(user.id);
}

export async function DELETE(req: Request) {
  const user = await currentUser();
  if (!user) return unauthorized();
  const productId = Number(new URL(req.url).searchParams.get("productId"));
  store.carts.set(
    user.id,
    (store.carts.get(user.id) ?? []).filter((i) => i.productId !== productId),
  );
  return cartResponse(user.id);
}
