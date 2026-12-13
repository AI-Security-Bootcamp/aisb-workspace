import { useMemo } from "react";
import { suggestionsFor } from "../assistant/suggestions";
import { useAskAssistant } from "../context";
import type { CellState } from "../store";
import { Icon } from "../ui/Icon";

/**
 * Questions worth asking the assistant about a cell as it stands, offered where
 * they apply: under the cell. Deliberately quiet, and absent when there is nothing apt to ask.
 */
export function Suggestions({ cell }: { cell: CellState }) {
  const ask = useAskAssistant();
  const suggestions = useMemo(() => suggestionsFor(cell), [cell]);
  if (ask === null || suggestions.length === 0) return null;
  return (
    <div className="suggestions">
      <Icon name="sparkle" size={13} />
      <span className="suggestions-label">Ask the assistant:</span>
      {suggestions.map((question) => (
        <button key={question} type="button" className="suggestion" onClick={() => ask(cell.id, question)}>
          {question}
        </button>
      ))}
    </div>
  );
}
