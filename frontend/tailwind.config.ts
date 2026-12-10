import type { Config } from "tailwindcss";

// Design tokens. Violet ("agent") is reserved for AI-generated content;
// blue ("signal") is for measured data and primary actions.
const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./dashboard/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        navy: { DEFAULT: "#0E1526", deep: "#0A101E" },
        panel: { DEFAULT: "#161D2E", raised: "#1C2438", hover: "#222B42" },
        line: { DEFAULT: "#27304A", strong: "#36405E" },
        ink: { DEFAULT: "#E6EAF2", muted: "#98A2B8", faint: "#6B7590" },
        signal: { DEFAULT: "#5B8CFF", soft: "#5B8CFF26" },
        agent: { DEFAULT: "#8B7CF6", soft: "#8B7CF626" },
        good: "#3FB68B",
        warn: "#E0A84F",
        bad: "#E5636B",
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', "system-ui", "sans-serif"],
      },
      fontSize: {
        // modular scale ~1.2
        xs: ["0.75rem", { lineHeight: "1.1rem" }],
        sm: ["0.8125rem", { lineHeight: "1.25rem" }],
        base: ["0.9375rem", { lineHeight: "1.5rem" }],
        lg: ["1.125rem", { lineHeight: "1.6rem" }],
        xl: ["1.35rem", { lineHeight: "1.8rem" }],
        "2xl": ["1.62rem", { lineHeight: "2rem" }],
        "3xl": ["1.95rem", { lineHeight: "2.3rem" }],
      },
      borderRadius: { panel: "10px", control: "6px" },
    },
  },
  plugins: [],
};
export default config;
