import { useEffect, useState } from "react";
import { useOpenFile, useWorkspace } from "../context";
import type { LabLocation, ListedFile } from "../protocol";
import { Icon } from "../ui/Icon";
import { Popover } from "../ui/Popover";

/**
 * The "Files" button: the lab file itself (where it is, and its page on
 * GitHub), then the files the lab's author suggests reading, such as
 * utilities and tests.
 */
export function FilesMenu({ files }: { files: ListedFile[] }) {
  const openFile = useOpenFile();
  return (
    <Popover
      className="menu files-menu"
      trigger={(open, toggle) => (
        <button
          type="button"
          className={open ? "button active" : "button"}
          title="This lab's file, and files that come with it, such as utilities and tests"
          aria-expanded={open}
          onClick={toggle}
        >
          <Icon name="file" size={14} /> <span className="button-label">Files</span>
        </button>
      )}
    >
      {(close) => (
        <>
          <ThisLab />
          <div className="menu-separator" />
          <div className="menu-heading">Comes with this lab</div>
          {files.length === 0 ? (
            <p className="menu-empty">This lab lists no files.</p>
          ) : (
            <div role="menu" aria-label="Files that come with this lab">
              {files.map((file) => (
                <button
                  key={file.path}
                  type="button"
                  role="menuitem"
                  className="menu-file"
                  onClick={() => {
                    close();
                    openFile({ path: file.path, line: null, endLine: null });
                  }}
                >
                  {file.name}
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </Popover>
  );
}

/** The lab file: its path, and a link to it on GitHub (asked for each time: the branch may have changed). */
function ThisLab() {
  const workspace = useWorkspace();
  // undefined while asking; null if the server could not say.
  const [location, setLocation] = useState<LabLocation | null | undefined>(undefined);

  useEffect(() => {
    let stillWanted = true;
    void workspace.labLocation().then((found) => {
      if (stillWanted) setLocation(found);
    });
    return () => {
      stillWanted = false;
    };
  }, [workspace]);

  return (
    <div className="this-lab">
      <div className="menu-heading">This lab</div>
      {location === undefined ? (
        <p className="menu-empty">…</p>
      ) : location === null ? (
        <p className="menu-empty">Could not find out where the lab file is.</p>
      ) : (
        <>
          <code className="this-lab-path" title="The lab file, relative to the repository">
            {location.path}
          </code>
          {location.github_url ? (
            <a
              className="this-lab-link"
              href={location.github_url}
              target="_blank"
              rel="noopener noreferrer"
              title="GitHub shows what was last pushed, not your latest changes"
            >
              <Icon name="globe" size={13} /> Open on GitHub ({location.branch})
            </a>
          ) : (
            <p className="menu-empty">{location.reason}</p>
          )}
        </>
      )}
    </div>
  );
}
