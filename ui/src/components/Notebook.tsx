import { Fragment, useCallback, useMemo, useRef, useState } from "react";
import { AddCell } from "../cells/AddCell";
import { CellView } from "../cells/CellView";
import { useWorkspace } from "../context";
import type { CellType, Person } from "../protocol";
import type { WorkspaceState } from "../store";
import { PartBoundary } from "../ui/ErrorBoundary";

interface NotebookProps {
  state: WorkspaceState;
  /** The cell to highlight for a moment; `count` grows with each request, so the same cell can be shown twice. */
  highlight: { id: string; count: number };
}

/** The cells in order, with a place to add a cell between any two. */
const NO_ONE: readonly Person[] = [];

export function Notebook({ state, highlight }: NotebookProps) {
  const workspace = useWorkspace();
  // Which cell should take focus; `request` grows so asking twice for the same cell works.
  const [focus, setFocus] = useState({ id: "", request: 0 });
  const requestFocus = useCallback((id: string) => setFocus((last) => ({ id, request: last.request + 1 })), []);

  const cells = useRef(state.cells);
  cells.current = state.cells;

  const addCell = async (cellType: CellType, after: string | null) => {
    const id = await workspace.insertCell(cellType, after);
    if (id !== null) requestFocus(id);
  };

  /** Shift+Enter: run this cell and go on to the next code cell, adding one below if there is none. */
  const runAndAdvance = useCallback(
    async (id: string) => {
      workspace.run([id]);
      const index = cells.current.findIndex((cell) => cell.id === id);
      const next = cells.current.slice(index + 1).find((cell) => cell.cell_type === "code");
      const nextId = next?.id ?? (await workspace.insertCell("code", id));
      if (nextId !== null) requestFocus(nextId);
    },
    [workspace, requestFocus],
  );

  const firstCode = state.cells.findIndex((cell) => cell.cell_type === "code");
  // The others working in each cell. A cell no one else is in gets the same empty list each
  // time, so that cells re-render only when someone arrives or leaves.
  const othersIn = useMemo(() => {
    const byCell = new Map<string, Person[]>();
    for (const person of state.people) {
      if (person.tab === state.tab || person.cell === null) continue;
      byCell.set(person.cell, [...(byCell.get(person.cell) ?? []), person]);
    }
    return byCell;
  }, [state.people, state.tab]);

  return (
    <div className="notebook">
      <AddCell onAdd={(cellType) => void addCell(cellType, null)} />
      {state.cells.map((cell, index) => (
        <Fragment key={cell.id}>
          <PartBoundary what="cell">
            <CellView
              cell={cell}
              isFirst={index === 0}
              isLast={index === state.cells.length - 1}
              hasCodeAbove={firstCode >= 0 && firstCode < index}
              diagnostics={state.diagnostics[cell.id]}
              input={state.input?.cellId === cell.id ? state.input : null}
              focusRequest={focus.id === cell.id ? focus.request : 0}
              highlight={highlight.id === cell.id ? highlight.count : 0}
              onRunAndAdvance={runAndAdvance}
              others={othersIn.get(cell.id) ?? NO_ONE}
            />
          </PartBoundary>
          <AddCell onAdd={(cellType) => void addCell(cellType, cell.id)} />
        </Fragment>
      ))}
    </div>
  );
}
