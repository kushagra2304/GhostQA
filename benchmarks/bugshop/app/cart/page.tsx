"use client";

import Link from "next/link";
import { useState } from "react";
import { ProductCard } from "@/components/ProductCard";
import { useBug, useSession } from "@/components/providers";
import { formatPrice } from "@/lib/format";
import type { ProductDTO } from "@/lib/serialize";
import { sendJson, useFetch } from "@/lib/useFetch";

type Cart = { items: { product: ProductDTO; quantity: number }[]; subtotal: number };

export default function CartPage() {
  const { user, loaded, refresh } = useSession();
  const [reload, setReload] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const cart = useFetch<Cart>(user ? "/api/cart" : null, reload);
  const negativeAllowed = useBug("cart_negative_quantity");
  // BUG-04: with the bug on, the cart asks for recommendations at a misspelled URL (404).
  const recsUrl = useBug("recommendations_404") ? "/api/recomendations" : "/api/recommendations";
  const recs = useFetch<{ products: ProductDTO[] }>(user ? recsUrl : null);

  async function update(productId: number, quantity: number) {
    if (!negativeAllowed && !(Number.isInteger(quantity) && quantity >= 1 && quantity <= 10)) {
      setError("Quantity must be between 1 and 10.");
      setReload((n) => n + 1);
      return;
    }
    const res = await sendJson("/api/cart", "PATCH", { productId, quantity });
    setError(res.ok ? null : res.data.error);
    setReload((n) => n + 1);
    await refresh();
  }

  async function remove(productId: number) {
    await sendJson(`/api/cart?productId=${productId}`, "DELETE");
    setReload((n) => n + 1);
    await refresh();
  }

  if (!loaded) return <p className="text-stone-500">Loading…</p>;
  if (!user) {
    return (
      <p>
        Please <Link href="/login?next=/cart" className="underline">log in</Link> to see your cart.
      </p>
    );
  }

  const items = cart.data?.items ?? [];

  return (
    <div className="space-y-8">
      <h1 className="text-2xl font-bold">Your cart</h1>
      {cart.data && items.length === 0 && (
        <p>
          Your cart is empty. <Link href="/products" className="underline">Browse products</Link>
        </p>
      )}
      {items.length > 0 && (
        <div className="space-y-4">
          <ul className="divide-y divide-stone-200 rounded-lg border border-stone-200 bg-white">
            {items.map(({ product, quantity }) => (
              <li key={product.id} className="flex flex-wrap items-center gap-4 p-4">
                <Link href={`/products/${product.id}`} className="flex-1 font-medium hover:underline">
                  {product.name}
                </Link>
                <label className="flex items-center gap-2 text-sm">
                  Qty
                  {/* BUG-17: with the bug on, there is no min/max and the server accepts negatives. */}
                  <input
                    key={`${product.id}-${quantity}-${reload}`}
                    type="number"
                    min={negativeAllowed ? undefined : 1}
                    max={negativeAllowed ? undefined : 10}
                    defaultValue={quantity}
                    onBlur={(e) => {
                      const q = Number(e.target.value);
                      if (q !== quantity) update(product.id, q);
                    }}
                    aria-label={`Quantity for ${product.name}`}
                    className="w-20 rounded border border-stone-300 px-2 py-1"
                  />
                </label>
                <span className="w-24 text-right">{formatPrice(product.price * quantity)}</span>
                <button onClick={() => remove(product.id)} className="text-sm text-red-600 hover:underline">
                  Remove
                </button>
              </li>
            ))}
          </ul>
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          <div className="flex flex-wrap items-center justify-end gap-4">
            <p className="text-lg">
              Subtotal: <strong data-testid="cart-subtotal">{formatPrice(cart.data!.subtotal)}</strong>
            </p>
            <Link href="/checkout" className="rounded bg-emerald-600 px-4 py-2 text-white hover:bg-emerald-700">
              Proceed to checkout
            </Link>
          </div>
        </div>
      )}
      {recs.data && recs.data.products.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-lg font-semibold">You may also like</h2>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
            {recs.data.products.map((p) => (
              <ProductCard key={p.id} product={p} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
