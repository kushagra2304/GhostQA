import { NextResponse } from "next/server";
import { isBugOn } from "@/lib/bugs";

// Security headers, set per request so the planted issues can be switched on with BUGS.
// Clean BugShop sends all of them; SEC-01..03 each remove one.
export function proxy() {
  const res = NextResponse.next();
  const frameProtection = !isBugOn("missing_frame_protection");
  if (!isBugOn("missing_csp")) {
    const csp = [
      "default-src 'self'",
      "script-src 'self' 'unsafe-inline'",
      "style-src 'self' 'unsafe-inline'",
      "img-src 'self' data:",
      "connect-src 'self'",
      "form-action 'self'",
      "base-uri 'self'",
      ...(frameProtection ? ["frame-ancestors 'none'"] : []),
    ].join("; ");
    res.headers.set("Content-Security-Policy", csp);
  }
  if (frameProtection) res.headers.set("X-Frame-Options", "DENY");
  if (!isBugOn("missing_nosniff")) res.headers.set("X-Content-Type-Options", "nosniff");
  res.headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
  return res;
}

export const config = {
  matcher: "/((?!_next/static|_next/image|favicon.ico).*)",
};
