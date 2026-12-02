"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useBug, useSession } from "@/components/providers";
import { formatPrice } from "@/lib/format";
import type { ProductDTO } from "@/lib/serialize";
import { sendJson, useFetch } from "@/lib/useFetch";

type Cart = { items: { product: ProductDTO; quantity: number }[]; subtotal: number };

const FIELDS = [
  { name: "fullName", label: "Full name", autoComplete: "name" },
  { name: "address", label: "Street address", autoComplete: "street-address" },
  { name: "city", label: "City", autoComplete: "address-level2" },
  { name: "postalCode", label: "Postal code", autoComplete: "postal-code" },
] as const;

export default function CheckoutPage() {
  const router = useRouter();
  const { user, loaded, refresh } = useSession();
  const cart = useFetch<Cart>(user ? "/api/cart" : null);
  const couponDead = useBug("coupon_button_dead");
  const mobileOverflow = useBug("checkout_mobile_overflow");

  const [shipping, setShipping] = useState({ fullName: "", address: "", city: "", postalCode: "" });
  const [couponInput, setCouponInput] = useState("");
  const [coupon, setCoupon] = useState<{ code: string; percent: number } | null>(null);
  const [couponMessage, setCouponMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [placing, setPlacing] = useState(false);

  async function applyCoupon() {
    // BUG-11: with the bug on, "Apply" does nothing: no request, no message.
    if (couponDead) return;
    if (!couponInput.trim()) {
      setCouponMessage("Enter a coupon code first.");
      return;
    }
    const res = await sendJson("/api/coupon", "POST", { code: couponInput });
    if (res.ok) {
      setCoupon(res.data);
      setCouponMessage(`Coupon ${res.data.code} applied: ${res.data.percent}% off.`);
    } else {
      setCoupon(null);
      setCouponMessage(res.data.error);
    }
  }

  async function placeOrder(e: React.FormEvent) {
    e.preventDefault();
    setPlacing(true);
    const res = await sendJson("/api/orders", "POST", { shipping, coupon: coupon?.code });
    setPlacing(false);
    if (!res.ok) {
      setError(res.data.error);
      return;
    }
    await refresh();
    router.push(`/orders/${res.data.order.id}?placed=1`);
  }

  if (!loaded) return <p className="text-stone-500">Loading…</p>;
  if (!user) {
    return (
      <p>
        Please <Link href="/login?next=/checkout" className="underline">log in</Link> to check out.
      </p>
    );
  }
  if (cart.data && cart.data.items.length === 0) {
    return (
      <p>
        Your cart is empty. <Link href="/products" className="underline">Browse products</Link>
      </p>
    );
  }

  const subtotal = cart.data?.subtotal ?? 0;
  const total = coupon ? Math.round(subtotal * (1 - coupon.percent / 100)) : subtotal;

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Checkout</h1>
      <div className="grid gap-8 md:grid-cols-2">
        <form id="checkout-form" onSubmit={placeOrder} className="space-y-4">
          <h2 className="font-semibold">Shipping address</h2>
          {FIELDS.map((f) => (
            <div key={f.name} className="space-y-1">
              <label htmlFor={f.name} className="block text-sm">
                {f.label}
              </label>
              <input
                id={f.name}
                required
                autoComplete={f.autoComplete}
                value={shipping[f.name]}
                onChange={(e) => setShipping({ ...shipping, [f.name]: e.target.value })}
                className="w-full rounded border border-stone-300 px-3 py-2"
              />
            </div>
          ))}
        </form>

        {/* BUG-18: with the bug on, the order summary has a fixed 720px width and
            pushes the page sideways on phones. */}
        <section
          data-testid="order-summary"
          className={`space-y-4 rounded-lg border border-stone-200 bg-white p-4 ${mobileOverflow ? "w-[720px]" : ""}`}
        >
          <h2 className="font-semibold">Order summary</h2>
          <ul className="space-y-1 text-sm">
            {cart.data?.items.map(({ product, quantity }) => (
              <li key={product.id} className="flex justify-between gap-4">
                <span>
                  {product.name} × {quantity}
                </span>
                <span>{formatPrice(product.price * quantity)}</span>
              </li>
            ))}
          </ul>
          <div className="space-y-1">
            <label htmlFor="coupon" className="block text-sm">
              Coupon code
            </label>
            <div className="flex gap-2">
              <input
                id="coupon"
                value={couponInput}
                onChange={(e) => setCouponInput(e.target.value)}
                placeholder="SAVE10"
                className="min-w-0 flex-1 rounded border border-stone-300 px-3 py-2"
              />
              <button type="button" onClick={applyCoupon} className="rounded border border-stone-300 px-3 py-2 hover:border-stone-500">
                Apply
              </button>
            </div>
            {couponMessage && <p role="status" className="text-sm text-stone-600">{couponMessage}</p>}
          </div>
          <p className="flex justify-between border-t border-stone-200 pt-3 text-lg">
            <span>Total</span>
            <strong data-testid="checkout-total">{formatPrice(total)}</strong>
          </p>
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          <button
            type="submit"
            form="checkout-form"
            disabled={placing}
            className="w-full rounded bg-emerald-600 px-4 py-2 text-white hover:bg-emerald-700 disabled:opacity-60"
          >
            {placing ? "Placing order…" : "Place order"}
          </button>
        </section>
      </div>
    </div>
  );
}
