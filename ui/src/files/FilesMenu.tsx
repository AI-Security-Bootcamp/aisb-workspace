import { useOpenFile } from "../context";
import type { ListedFile } from "../protocol";
import { Icon } from "../ui/Icon";
import { Popover } from "../ui/Popover";

/** The "Files" button: the files the lab's author suggests reading, such as utilities and tests. */
export function FilesMenu({ files }: { files: ListedFile[] }) {
  const openFile = useOpenFile();
  return (
    <Popover
      className="menu"
      trigger={(open, toggle) => (
        <button
          type="button"
          className={open ? "button active" : "button"}
          title="Files that come with this lab, such as utilities and tests"
          aria-expanded={open}
          onClick={toggle}
        >
          <Icon name="file" size={14} /> <span className="button-label">Files</span>
        </button>
      )}
    >
      {(close) =>
        files.length === 0 ? (
          <p className="menu-empty">This lab lists no files.</p>
        ) : (
          <div role="menu">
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
        )
      }
    </Popover>
  );
}
