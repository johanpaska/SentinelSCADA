/** Colour tokens shared by SVG drawings and charts (mirror tailwind.config.ts). */
export const C = {
  canvas: "#141618",
  panel: "#1c1f22",
  raised: "#24282c",
  sunken: "#171a1c",
  line: "#30343a",
  lineSoft: "#272b2f",
  ink: "#e6e7e8",
  ink2: "#a8acb1",
  ink3: "#6f747a",
  accent: "#5a9bd4",
  warn: "#e3a32b",
  alarm: "#d8442f",
  ok: "#46a86f",
  track: "#2a2e33",
  band: "#4a5057",
  pipe: "#62676e",
  pipeIdle: "#3d4247",
  equip: "#2a2e33",
} as const;

export const TOOLTIP_STYLE = {
  backgroundColor: "#1c1f22",
  border: "1px solid #30343a",
  borderRadius: 2,
  fontSize: 12,
  color: "#e6e7e8",
} as const;

export const AXIS_TICK = { fontSize: 11, fill: "#6f747a" } as const;
