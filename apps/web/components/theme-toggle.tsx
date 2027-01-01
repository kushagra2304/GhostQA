"use client";

import { Moon, Sun } from "lucide-react";
import { THEME_KEY } from "@/components/theme-toggle-script";
import { Button } from "@/components/ui/button";

export function ThemeToggle() {
  function toggle() {
    const root = document.documentElement;
    const apply = () => {
      const dark = root.classList.toggle("dark");
      try {
        localStorage.setItem(THEME_KEY, dark ? "dark" : "light");
      } catch {
        // Private windows may refuse storage; the choice then lasts until the page is closed.
      }
    };
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!still && document.startViewTransition) document.startViewTransition(apply);
    else apply();
  }

  return (
    <Button variant="ghost" size="icon" onClick={toggle} aria-label="Switch between light and dark mode">
      <Moon className="dark:hidden" aria-hidden />
      <Sun className="hidden dark:block" aria-hidden />
    </Button>
  );
}
