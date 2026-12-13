// Who else is in this Workspace, in the top bar: a chip per person in their
// colour. Clicking someone goes to the cell they are in; clicking yourself
// changes the name the others see.

import { useState } from "react";
import { useRevealCell } from "../context";
import type { Person } from "../protocol";
import { NameDialog } from "./NameDialog";

/** The style that gives an element a person's colour (see people.css). */
export function personColour(person: Person): React.CSSProperties {
  return { "--person": `var(--person-${person.colour})` } as React.CSSProperties;
}

export function People({ people, tab }: { people: Person[]; tab: string }) {
  const revealCell = useRevealCell();
  const [renaming, setRenaming] = useState(false);
  // Alone, there is no one to show.
  if (people.length < 2) return null;

  return (
    <span className="people" aria-label="People in this Workspace">
      {people.map((person) => {
        const isMe = person.tab === tab;
        const where = person.cell ? "click to go to their cell" : "not in a cell";
        return (
          <button
            key={person.tab}
            type="button"
            className={isMe ? "person me" : "person"}
            style={personColour(person)}
            title={isMe ? `${person.name} (you): click to change your name` : `${person.name}: ${where}`}
            onClick={() => (isMe ? setRenaming(true) : person.cell && revealCell(person.cell))}
          >
            {initials(person.name)}
          </button>
        );
      })}
      {renaming && <NameDialog onClose={() => setRenaming(false)} />}
    </span>
  );
}

/** "Sam Smith" → "SS", "Guest 2" → "G2". */
export function initials(name: string): string {
  const words = name.split(/\s+/).filter(Boolean);
  return words.length > 1 ? (words[0][0] + words[1][0]).toUpperCase() : name.slice(0, 2).toUpperCase();
}
