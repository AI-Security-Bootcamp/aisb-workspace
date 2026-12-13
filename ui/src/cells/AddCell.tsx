import type { CellType } from "../protocol";
import { Icon } from "../ui/Icon";

/** The thin strip between two cells; hovering it (or tabbing to it) offers to add a cell there. */
export function AddCell({ onAdd }: { onAdd(cellType: CellType): void }) {
  return (
    <div className="add-cell">
      <button type="button" title="Add a code cell here" onClick={() => onAdd("code")}>
        <Icon name="plus" size={12} /> Code
      </button>
      <button type="button" title="Add a text cell here, for your notes" onClick={() => onAdd("markdown")}>
        <Icon name="plus" size={12} /> Text
      </button>
    </div>
  );
}
