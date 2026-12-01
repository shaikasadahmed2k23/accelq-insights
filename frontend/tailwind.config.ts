import type { Config } from "tailwindcss";

// Every colour comes from a CSS variable in src/styles/tokens.css, so the palette changes in one
// place. Tailwind's default colour palette is replaced, not extended, so off-palette colours
// (purple, gradients...) are simply not available.

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    colors: {
      transparent: "transparent",
      current: "currentColor",
      white: "#FFFFFF",
      bg: "var(--bg)",
      surface: "var(--surface)",
      border: "var(--border)",
      text: "var(--text)",
      muted: "var(--text-muted)",
      accent: "var(--accent)",
      pass: "var(--pass)",
      fail: "var(--fail)",
      neutral: "var(--neutral)",
      subtle: "var(--subtle)",
      "accent-hover": "var(--accent-hover)",
      "neutral-soft": "var(--neutral-soft)",
    },
    fontFamily: {
      sans: ['"Inter Variable"', "Inter", "system-ui", "sans-serif"],
    },
    borderRadius: { none: "0", sm: "4px", DEFAULT: "8px", md: "8px", full: "9999px" },
    boxShadow: { none: "none" },
    extend: {
      fontSize: { "2xs": ["11px", "16px"] },
    },
  },
  plugins: [],
} satisfies Config;
