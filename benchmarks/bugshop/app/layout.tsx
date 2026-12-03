import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { Footer } from "@/components/Footer";
import { Header } from "@/components/Header";
import { Providers } from "@/components/providers";
import { parseBugs } from "@/lib/bugs";
import "./globals.css";

export const metadata: Metadata = {
  title: "BugShop",
  description: "A small demo store with switchable planted bugs, used to benchmark GhostQA.",
};

/** Reads BUGS at request time (not build time) so one build serves every bug setting. */
async function App({ children }: { children: React.ReactNode }) {
  await connection();
  const flags = parseBugs(process.env.BUGS);
  return (
    <Providers flags={flags}>
      <Header />
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">{children}</main>
      <Footer />
      {/* SEC-05: with the bug on, a config script ships a secret API key to every visitor. */}
      {flags.leaked_secret_js && <script src="/api/config.js" defer />}
      {/* SEC-06: with the bug on, the site loads jQuery 1.12.4, which has known vulnerabilities. */}
      {flags.vulnerable_jquery && <script src="/vendor/jquery-1.12.4.min.js" defer />}
    </Providers>
  );
}

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="flex min-h-full flex-col">
        <Suspense fallback={<p className="p-8 text-stone-500">Loading BugShop…</p>}>
          <App>{children}</App>
        </Suspense>
      </body>
    </html>
  );
}
