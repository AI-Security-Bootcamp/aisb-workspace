// The labs Workspace can open: each by its title, with where it is.

import { useEffect, useState } from "react";
import { useWorkspace } from "../context";
import type { LabEntry } from "../protocol";
import { Icon } from "../ui/Icon";
import { LabTitle } from "./LabTitle";

interface LabListProps {
  /** The open file's path, whose lab is marked in the list; null if none is open. */
  current: string | null;
  onChoose(lab: LabEntry): void;
}

export function LabList({ current, onChoose }: LabListProps) {
  const workspace = useWorkspace();
  // undefined while asking; null if the server could not say.
  const [labs, setLabs] = useState<LabEntry[] | null | undefined>(undefined);

  useEffect(() => {
    let stillWanted = true;
    void workspace.listLabs().then((found) => {
      if (stillWanted) setLabs(found);
    });
    return () => {
      stillWanted = false;
    };
  }, [workspace]);

  if (labs === undefined) return <p className="menu-empty">Finding labs…</p>;
  if (labs === null) return <p className="menu-empty">Could not list the labs. Is Workspace still running?</p>;
  if (labs.length === 0) return <p className="menu-empty">There are no labs (files named *_workspace.py) here.</p>;

  return (
    <div role="menu" className="lab-list">
      {labs.map((lab) => {
        const { path, title, opens, copy } = lab;
        const open = opens === current;
        return (
          <button
            key={path}
            type="button"
            role="menuitem"
            className={`lab${open ? " current" : ""}${copy ? " copy" : ""}`}
            aria-current={open ? "true" : undefined}
            title={`The work is in ${opens}`}
            onClick={() => onChoose(lab)}
          >
            <span className="lab-name">
              <LabTitle title={title ?? path.split("/").at(-1) ?? path} />
              <span className="lab-path">{path}</span>
            </span>
            {open && <Icon name="check" size={13} />}
          </button>
        );
      })}
    </div>
  );
}
