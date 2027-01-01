// The lab's title in the top bar, which opens the list of labs to switch to.

import { useState } from "react";
import { useWorkspace } from "../context";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { Icon } from "../ui/Icon";
import { Popover } from "../ui/Popover";
import { CopyLabDialog } from "./CopyLabDialog";
import { LabList } from "./LabList";
import { LabTitle } from "./LabTitle";

interface LabsMenuProps {
  title: string;
  /** The open lab's path, relative to the repository. */
  path: string;
}

export function LabsMenu({ title, path }: LabsMenuProps) {
  const workspace = useWorkspace();
  const [chosen, setChosen] = useState<string | null>(null);
  const [copying, setCopying] = useState(false);

  return (
    <>
      <Popover
        className="menu labs-menu"
        align="left"
        trigger={(open, toggle) => (
          <button
            type="button"
            className={open ? "title-button active" : "title-button"}
            title={`${path}: open another lab`}
            aria-expanded={open}
            onClick={toggle}
          >
            <LabTitle title={title} />
            <Icon name="chevronDown" size={13} />
          </button>
        )}
      >
        {(close) => (
          <>
            <LabList
              current={path}
              onChoose={(choice) => {
                close();
                if (choice.opens !== path) setChosen(choice.path);
              }}
            />
            <div className="menu-separator" />
            <button
              type="button"
              role="menuitem"
              className="menu-action"
              title="Copy this lab, as it is now, to work on it on your own"
              onClick={() => {
                close();
                setCopying(true);
              }}
            >
              <Icon name="plus" size={13} /> Copy this lab…
            </button>
          </>
        )}
      </Popover>

      {copying && <CopyLabDialog onClose={() => setCopying(false)} />}
      {chosen !== null && (
        <ConfirmDialog
          title="Open another lab?"
          confirmLabel="Open lab"
          onCancel={() => setChosen(null)}
          onConfirm={() => {
            setChosen(null);
            void workspace.openLab(chosen);
          }}
        >
          <p>
            <code>{chosen}</code> opens in place of this lab. Python stops, so its variables are cleared and anything
            running is interrupted. Your work in this lab is saved and is here when you open it again.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
