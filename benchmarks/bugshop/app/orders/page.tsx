"use client";

import Link from "next/link";
import { useSession } from "@/components/providers";
import { formatDate, formatPrice } from "@/lib/format";
import type { Order } from "@/lib/store";
import { useFetch } from "@/lib/useFetch";

export default function OrdersPage() {
  const { user, loaded } = useSession();
  const { data, loading } = useFetch<{ orders: Order[] }>(user ? "/api/orders" : null);

  if (!loaded) return <p className="text-stone-500">Loading…</p>;
  if (!user) {
    return (
      <p>
        Please <Link href="/login?next=/orders" className="underline">log in</Link> to see your orders.
      </p>
    );
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Order history</h1>
      {loading && <p className="text-stone-500">Loading orders…</p>}
      {data && data.orders.length === 0 && (
        <p>
          You have not placed any orders yet. <Link href="/products" className="underline">Start shopping</Link>
        </p>
      )}
      {data && data.orders.length > 0 && (
        <ul className="divide-y divide-stone-200 rounded-lg border border-stone-200 bg-white">
          {data.orders.map((o) => (
            <li key={o.id}>
              <Link href={`/orders/${o.id}`} className="flex flex-wrap justify-between gap-2 p-4 hover:bg-stone-50">
                <span className="font-medium">Order #{o.id}</span>
                <span className="text-sm text-stone-600">{formatDate(o.createdAt)}</span>
                <span className="text-sm capitalize">{o.status}</span>
                <span>{formatPrice(o.total)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
