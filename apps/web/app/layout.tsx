import type { Metadata } from "next";
import localFont from "next/font/local";
import { AuthProvider } from "@/components/auth";
import { AppHeader } from "@/components/shell";
import { THEME_SCRIPT } from "@/components/theme-toggle-script";
import "./globals.css";

// The font files are in the repo (SIL Open Font License, see fonts/OFL.txt), so a build never depends on a download.
// Body text is loaded as --font-sans, the variable the shadcn theme reads; headings use --font-display.
const sans = localFont({ src: "./fonts/geist-latin-wght-normal.woff2", variable: "--font-sans", weight: "100 900" });
const mono = localFont({ src: "./fonts/geist-mono-latin-wght-normal.woff2", variable: "--font-geist-mono", weight: "100 900", preload: false });
const display = localFont({ src: "./fonts/schibsted-grotesk-latin-wght-normal.woff2", variable: "--font-display", weight: "400 900" });

export const metadata: Metadata = {
  title: "GhostQA: find bugs before your customers do",
  description: "An AI agent that tests your web app like a real user and reports bugs with evidence.",
  openGraph: {
    title: "GhostQA: seven things are broken on this page. How many can you spot?",
    description: "An AI agent that tests your web app like a real user and reports bugs with evidence.",
    type: "website",
  },
  twitter: { card: "summary_large_image" },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // The theme script adds classes to <html> before React starts, so React must not complain about them.
    <html lang="en" suppressHydrationWarning className={`${sans.variable} ${mono.variable} ${display.variable} h-full antialiased`}>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="flex min-h-full flex-col">
        <AuthProvider>
          <AppHeader />
          {/* The home page marks itself data-full-width and lays out its own bands. */}
          <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 has-data-[full-width]:max-w-none has-data-[full-width]:p-0 sm:px-6">
            {children}
          </main>
        </AuthProvider>
      </body>
    </html>
  );
}
