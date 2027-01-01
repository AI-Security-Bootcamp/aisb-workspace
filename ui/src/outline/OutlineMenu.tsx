import { type Heading, outlineOf } from "../markdown/parse";
import type { CellState } from "../store";
import { Icon, type IconName } from "../ui/Icon";
import { Popover } from "../ui/Popover";
import { isExercise, type Progress, progressOf } from "./progress";

interface OutlineEntry extends Heading {
  cellId: string;
  /** For an exercise: how far the participant is with it. */
  progress: Progress | null;
}

const PROGRESS_MARKS: Record<Progress, { icon: IconName; label: string }> = {
  not_started: { icon: "circle", label: "Not started" },
  started: { icon: "circleHalf", label: "Started" },
  done: { icon: "check", label: "Done" },
};

/** The headings of the instructions, in order, with the progress of each exercise. */
export function outlineOfNotebook(cells: CellState[]): OutlineEntry[] {
  const headings = cells.flatMap((cell, index) =>
    cell.cell_type === "markdown" ? outlineOf(cell.source).map((heading) => ({ ...heading, cell, index })) : [],
  );
  return headings.map(({ cell, index, ...heading }, position) => {
    // An exercise reaches to the next heading that is not below its own.
    const next = headings.slice(position + 1).find((other) => other.level <= heading.level);
    const section = isExercise(heading.text) ? cells.slice(index + 1, next?.index) : [];
    return { ...heading, cellId: cell.id, progress: progressOf(section) };
  });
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
                {entry.progress && <ProgressMark progress={entry.progress} />}
                {entry.text}
              </button>
            ))}
          </nav>
        );
      }}
    </Popover>
  );
}

function ProgressMark({ progress }: { progress: Progress }) {
  const { icon, label } = PROGRESS_MARKS[progress];
  return (
    <span className={`progress-mark ${progress}`} role="img" aria-label={label} title={label}>
      <Icon name={icon} size={14} />
    </span>
  );
}
