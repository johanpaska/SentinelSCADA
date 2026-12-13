import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      colors: {
        canvas: "#141618",
        panel: "#1c1f22",
        raised: "#24282c",
        sunken: "#171a1c",
        line: { DEFAULT: "#30343a", soft: "#272b2f" },
        ink: { DEFAULT: "#e6e7e8", 2: "#a8acb1", 3: "#6f747a" },
        accent: "#5a9bd4",
        warn: "#e3a32b",
        alarm: "#d8442f",
        ok: "#46a86f",
      },
    },
  },
  plugins: [],
};

export default config;
