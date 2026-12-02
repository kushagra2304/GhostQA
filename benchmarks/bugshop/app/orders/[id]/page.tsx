"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useBug, useSession } from "@/components/providers";
import { formatDate, formatPrice } from "@/lib/format";
import type { Order, ShippingAddress } from "@/lib/store";
import { useFetch } from "@/lib/useFetch";

function shippingName(order: Order, legacyField: boolean): string {
  if (legacyField) {
    // BUG-13: with the bug on, the page reads an old field name that the API no
    // longer returns. This throws a TypeError while rendering and the whole page
    // crashes (blank page with "Application error").
    const legacy = order as unknown as { shippingAddress: ShippingAddress };
    return legacy.shippingAddress.fullName;
  }
  return order.shipping.fullName;
}

export default function OrderDetailPage() {
  const { id } = useParams<{ id: string }>();
  const placed = useSearchParams().get("placed") === "1";
  const { user, loaded } = useSession();
  const crash = useBug("order_detail_crash");
  const { data, error, loading } = useFetch<{ order: Order }>(user ? `/api/orders/${id}` : null);

  if (!loaded) return <p className="text-stone-500">Loading…</p>;
  if (!user) {
    return (
      <p>
        Please <Link href={`/login?next=/orders/${id}`} className="underline">log in</Link> to see this order.
      </p>
    );
  }
  if (loading) return <p className="text-stone-500">Loading order…</p>;
  if (error || !data) return <p>{error ?? "Order not found."}</p>;

  const o = data.order;
  return (
    <div className="space-y-6">
      {placed && (
        <p role="status" className="rounded bg-emerald-50 p-3 text-emerald-800">
          Thank you! Your order has been placed.
        </p>
      )}
      <h1 className="text-2xl font-bold">Order #{o.id}</h1>
      <p className="text-sm text-stone-600">
        Placed {formatDate(o.createdAt)} · <span className="capitalize">{o.status}</span>
      </p>
      <ul className="divide-y divide-stone-200 rounded-lg border border-stone-200 bg-white">
        {o.items.map((i) => (
          <li key={i.productId} className="flex justify-between gap-4 p-3">
            <span>
              {i.name} × {i.quantity}
            </span>
            <span>{formatPrice(i.price * i.quantity)}</span>
          </li>
        ))}
      </ul>
      <p className="text-lg">
        Total: <strong>{formatPrice(o.total)}</strong>
      </p>
      <section className="text-sm">
        <h2 className="font-semibold">Shipping to</h2>
        <p>{shippingName(o, crash)}</p>
        <p>{o.shipping.address}</p>
        <p>
          {o.shipping.city} {o.shipping.postalCode}
        </p>
      </section>
      <Link href="/orders" className="text-sm underline">
        Back to order history
      </Link>
    </div>
  );
}
