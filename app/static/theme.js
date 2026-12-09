// Light / dark theme. Loaded in <head> so the page never flashes the wrong colours.
// Follows the device setting until the person picks one with the sun/moon button.
"use strict";
(() => {
  const KEY = "tm.theme";
  const ICONS = {
    // shown on the button: the theme you would switch to
    light: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    dark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/></svg>',
  };
  const saved = () => { try { return localStorage.getItem(KEY); } catch { return null; } };
  const system = () => matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";

  function apply(theme) {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "light" ? "#f7f5f0" : "#111110");
    for (const b of document.querySelectorAll(".theme-btn")) {
      const next = theme === "light" ? "dark" : "light";
      b.innerHTML = ICONS[next];
      b.title = `Switch to ${next} theme`;
      b.setAttribute("aria-label", b.title);
    }
  }

  apply(saved() || system());
  matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => { if (!saved()) apply(system()); });
  document.addEventListener("DOMContentLoaded", () => {
    apply(document.documentElement.dataset.theme);
    for (const b of document.querySelectorAll(".theme-btn")) {
      b.onclick = () => {
        const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
        try { localStorage.setItem(KEY, next); } catch {}
        apply(next);
      };
    }
  });
})();
