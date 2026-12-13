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
  clock: "M12 4.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15zM12 8v4.5l3 1.5",
  chevronDown: "M6 9l6 6 6-6",
  file: "M6 3h8l4 4v14H6zM14 3v4h4",
  list: "M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01",
  pencil: "M4 20l4-1L19 8l-3-3L5 16zM14 7l3 3",
} as const;

const SOLIDS = {
  play: "M7 4.5v15l12-7.5z",
  stop: "M6.5 6.5h11v11h-11z",
  playAll: "M4 5v14l9-7zM13 5v14l9-7z",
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
