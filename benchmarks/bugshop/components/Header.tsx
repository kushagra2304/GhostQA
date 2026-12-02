"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useSession } from "./providers";

export function Header() {
  const { user, loaded, cartCount, refresh } = useSession();
  const router = useRouter();

  async function logout() {
    await fetch("/api/auth/logout", { method: "POST" });
    await refresh();
    router.push("/");
  }

  return (
    <header className="border-b border-stone-200 bg-white">
      <nav className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3 text-sm">
        <Link href="/" className="mr-auto text-lg font-bold tracking-tight">
          Bug<span className="text-emerald-600">Shop</span>
        </Link>
        <Link href="/products" className="hover:underline">
          Products
        </Link>
        <Link href="/search" className="hover:underline">
          Search
        </Link>
        <Link href="/cart" className="hover:underline">
          Cart{cartCount > 0 && <span className="ml-1 rounded-full bg-emerald-600 px-1.5 text-xs text-white">{cartCount}</span>}
        </Link>
        {loaded &&
          (user ? (
            <>
              <Link href="/orders" className="hover:underline">
                Orders
              </Link>
              <Link href="/profile" className="hover:underline">
                Profile
              </Link>
              <button onClick={logout} className="hover:underline">
                Log out
              </button>
            </>
          ) : (
            <>
              <Link href="/login" className="hover:underline">
                Log in
              </Link>
              <Link href="/signup" className="rounded bg-stone-900 px-3 py-1.5 text-white hover:bg-stone-700">
                Sign up
              </Link>
            </>
          ))}
      </nav>
    </header>
  );
}
