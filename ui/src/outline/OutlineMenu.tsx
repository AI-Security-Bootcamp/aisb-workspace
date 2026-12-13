import { type Heading, outlineOf } from "../markdown/parse";
import type { CellState } from "../store";
import { Icon } from "../ui/Icon";
import { Popover } from "../ui/Popover";

interface OutlineEntry extends Heading {
  cellId: string;
}

/** The headings of the instructions, in order. */
function outlineOfNotebook(cells: CellState[]): OutlineEntry[] {
  return cells
    .filter((cell) => cell.cell_type === "markdown")
    .flatMap((cell) => outlineOf(cell.source).map((heading) => ({ ...heading, cellId: cell.id })));
}

function scrollToHeading(entry: OutlineEntry): void {
  // Ids are unique within a cell only, so look inside the heading's own cell.
  const cell = document.querySelector(`[data-cell-id="${CSS.escape(entry.cellId)}"]`);
  const heading = cell?.querySelector(`[id="${CSS.escape(entry.id)}"]`) ?? cell;
  heading?.scrollIntoView({ behavior: "smooth", block: "start" });
}

/** The "Outline" button: a table of contents made from the instructions' headings. */
export function OutlineMenu({ cells }: { cells: CellState[] }) {
  return (
    <Popover
      className="menu outline"
      trigger={(open, toggle) => (
        <button
          type="button"
          className={open ? "button active" : "button"}
          title="Jump to a section of this lab"
          aria-expanded={open}
          onClick={toggle}
        >
          <Icon name="list" size={14} /> <span className="button-label">Outline</span>
        </button>
      )}
    >
      {(close) => {
        // Worked out only while the outline is open.
        const entries = outlineOfNotebook(cells);
        if (entries.length === 0) return <p className="menu-empty">This lab has no headings.</p>;
        return (
          <nav aria-label="Outline">
            {entries.map((entry) => (
              <button
                key={`${entry.cellId}/${entry.id}`}
                type="button"
                className={`outline-entry level-${entry.level}`}
                onClick={() => {
                  close();
                  scrollToHeading(entry);
                }}
              >
                {entry.text}
              </button>
            ))}
          </nav>
        );
      }}
    </Popover>
  );
}
