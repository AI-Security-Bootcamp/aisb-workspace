// A handful of inline SVG icons (24x24), so the interface needs no icon font.
// Icons are decoration: a button that shows only an icon names itself with
// `aria-label` and `title` (see IconButton).

const OUTLINES = {
  plus: "M12 5v14M5 12h14",
  trash: "M4 7h16M10 11v6M14 11v6M6 7l1 12h10l1-12M9 7V4h6v3",
  up: "M12 19V5M6 11l6-6 6 6",
  down: "M12 5v14M6 13l6 6 6-6",
  check: "M5 12.5l4.5 4.5L19 7.5",
  x: "M6 6l12 12M18 6L6 18",
  restart: "M4 12a8 8 0 1 0 2.6-5.9M4 4v4.5h4.5",
  undo: "M9 6L4 11l5 5M4 11h10.5a4.5 4.5 0 0 1 0 9H11",
  redo: "M15 6l5 5-5 5M20 11H9.5a4.5 4.5 0 0 0 0 9H13",
  circle: "M12 5.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13z",
  // Half full: two strokes fill the circle's right half.
  circleHalf: "M12 5.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM12 5.5v13M13.6 7.5v9M15.4 8.5v7M17 10.5v3",
  clock: "M12 4.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15zM12 8v4.5l3 1.5",
  chevronDown: "M6 9l6 6 6-6",
  file: "M6 3h8l4 4v14H6zM14 3v4h4",
  list: "M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01",
  pencil: "M4 20l4-1L19 8l-3-3L5 16zM14 7l3 3",
  chevronRight: "M9 6l6 6-6 6",
  eye: "M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  search: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5L20 20",
  terminal: "M4 5h16v14H4zM7.5 9.5l3 2.5-3 2.5M12.5 14.5h4",
  // Forwarded ports: traffic both ways.
  ports: "M4 8h14M14 4l4 4-4 4M20 16H6M10 12l-4 4 4 4",
  external: "M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",
  globe:
    "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM3.5 12h17M12 3.5c2.5 2.6 2.5 14.4 0 17M12 3.5c-2.5 2.6-2.5 14.4 0 17",
  chart: "M4 4v16h16M8.5 16v-5M13 16V7M17.5 16v-7",
  diff: "M8 3v12M5 12l3 3 3-3M16 21V9M13 12l3-3 3 3",
  // The theme: light, dark, and following the system (half light, half dark).
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4",
  moon: "M19 14.5A7.5 7.5 0 0 1 9.5 5a7.5 7.5 0 1 0 9.5 9.5z",
  contrast: "M12 4.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15zM12 4.5v15M12 8h3.5M12 12h4M12 16h3.5",
  // The assistant's mark, wherever something is its doing.
  sparkle:
    "M12 3l1.9 5.6L19.5 10.5 13.9 12.4 12 18l-1.9-5.6L4.5 10.5l5.6-1.9zM19 16l.7 2.3L22 19l-2.3.7L19 22l-.7-2.3L16 19l2.3-.7z",
} as const;

const SOLIDS = {
  play: "M7 4.5v15l12-7.5z",
  stop: "M6.5 6.5h11v11h-11z",
  playAll: "M4 5v14l9-7zM13 5v14l9-7z",
  send: "M4 12l16-8-6 16-3-6.5z",
  dot: "M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10z",
  more: "M6.5 12a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0zM13.5 12a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0zM20.5 12a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0z",
} as const;

export type IconName = keyof typeof OUTLINES | keyof typeof SOLIDS;

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  const solid = name in SOLIDS;
  const path = solid ? SOLIDS[name as keyof typeof SOLIDS] : OUTLINES[name as keyof typeof OUTLINES];
  return (
    <svg
      className="icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={solid ? "currentColor" : "none"}
      stroke="currentColor"
      strokeWidth={solid ? 0 : 1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={path} />
    </svg>
  );
}
