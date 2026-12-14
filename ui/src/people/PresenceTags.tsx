// The names of the others working in a cell, in the cell's margin.

import type { Person } from "../protocol";
import { personColour } from "./People";

export function PresenceTags({ people }: { people: readonly Person[] }) {
  if (people.length === 0) return null;
  return (
    <span className="presence-tags">
      {people.map((person) => (
        <span key={person.tab} className="presence-tag" style={personColour(person)} title={`${person.name} is here`}>
          {person.name}
        </span>
      ))}
    </span>
  );
}
