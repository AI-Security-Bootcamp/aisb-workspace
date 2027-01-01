// A lab's title, cut off at the end when there is no room for it. A copy's number stays in
// view, or "Monitoring" and its copy "Monitoring (2)" would look the same.

/** The number Workspace gives a copy, at the end of its title (server/workspace.py). */
const COPY_NUMBER = / \(\d+\)$/;

/** The title without a copy's number, and the number: ["Monitoring", " (2)"], or ["Monitoring", ""]. */
export function splitCopyNumber(title: string): [string, string] {
  const number = COPY_NUMBER.exec(title)?.[0] ?? "";
  return [title.slice(0, title.length - number.length), number];
}

export function LabTitle({ title }: { title: string }) {
  const [rest, number] = splitCopyNumber(title);
  return (
    <span className="lab-title">
      <span className="lab-title-text">{rest}</span>
      {number && <span className="copy-number">{number}</span>}
    </span>
  );
}
