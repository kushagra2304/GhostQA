import { NextResponse, type NextRequest } from "next/server";
import { isBugOn } from "@/lib/bugs";

// Security headers, set per request so the planted issues can be switched on with BUGS.
// Clean BugShop sends all of them; SEC-01..03 each remove one.
// SEC-09 and SEC-11 (Phase 7) are planted here too.
const EXPOSED_ENV = [
  "# BugShop server settings (planted: SEC-09, fake values)",
  "DATABASE_URL=postgres://bugshop:" + "bugshop-db-pass" + "@db:5432/bugshop",
  "SESSION_SECRET=" + "bugshop-dev-" + "session-secret",
  "SMTP_PASSWORD=" + "not-a-real-" + "password",
  "",
].join("\n");

export function proxy(req: NextRequest) {
  // SEC-09: with the bug on, the server's .env file is downloadable.
  if (req.nextUrl.pathname === "/.env" && isBugOn("exposed_env_file")) {
    return new NextResponse(EXPOSED_ENV, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
  }
  const res = NextResponse.next();
  // SEC-11: with the bug on, the API trusts any Origin and allows credentials (CORS misconfiguration).
  const origin = req.headers.get("origin");
  if (origin && req.nextUrl.pathname.startsWith("/api/") && isBugOn("cors_reflect_origin")) {
    res.headers.set("Access-Control-Allow-Origin", origin);
    res.headers.set("Access-Control-Allow-Credentials", "true");
    res.headers.set("Vary", "Origin");
  }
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
