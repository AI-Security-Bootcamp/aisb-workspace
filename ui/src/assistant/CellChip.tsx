import { useRevealCell } from "../context";

/** A cell's id as a chip; clicking it scrolls to the cell and highlights it for a moment. */
export function CellChip({ id }: { id: string }) {
  const revealCell = useRevealCell();
  return (
    <button type="button" className="cell-ref" title="Go to this cell" onClick={() => revealCell(id)}>
      {id}
    </button>
  );
}
