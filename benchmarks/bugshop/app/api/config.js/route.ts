import { connection } from "next/server";
import { isBugOn } from "@/lib/bugs";

// SEC-05: a "config" script that leaks a server-side secret to the browser.
// The fake key is assembled at runtime so secret scanners on the repository do not flag
// this source file; GhostQA must find it in what the browser actually downloads.
const FAKE_STRIPE_SECRET = ["sk", "live", "51Gh0stQAplantedTESTkey0000000000"].join("_");

export async function GET() {
  await connection(); // read the bug flag per request, not at build time
  if (!isBugOn("leaked_secret_js")) return new Response("Not found", { status: 404 });
  const body = `window.__SHOP_CONFIG__ = ${JSON.stringify({ currency: "USD", stripeSecretKey: FAKE_STRIPE_SECRET })};\n`;
  return new Response(body, { headers: { "Content-Type": "application/javascript; charset=utf-8" } });
}
