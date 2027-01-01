import { useEffect, useState } from "react";
import { useOpenFile, useWorkspace } from "../context";
import type { FileLinks, ListedFile, View } from "../protocol";
import { Icon } from "../ui/Icon";
import { Popover } from "../ui/Popover";
import { ViewLink } from "../views/ViewLink";

/**
 * The "Files" button: the lab file itself, then the files the lab's author
 * suggests reading (utilities, tests), each with a link to its page on GitHub,
 * and the pages the assistant made.
 */
export function FilesMenu({ files, views }: { files: ListedFile[]; views: View[] }) {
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
      {(close) => <FileList files={files} views={views} close={close} />}
    </Popover>
  );
}

function FileList({ files, views, close }: { files: ListedFile[]; views: View[]; close(): void }) {
  const workspace = useWorkspace();
  const openFile = useOpenFile();
  // undefined while asking (each time the menu opens: the branch may have changed); null if unknown.
  const [links, setLinks] = useState<FileLinks | null | undefined>(undefined);

  useEffect(() => {
    let stillWanted = true;
    void workspace.fileLinks().then((found) => {
      if (stillWanted) setLinks(found);
    });
    return () => {
      stillWanted = false;
    };
  }, [workspace]);

  return (
    <>
      <div className="menu-heading">This lab</div>
      <div className="file-row">
        <code className="this-lab-path" title="The lab file, relative to the repository">
          {links?.lab.path ?? "…"}
        </code>
        <GitHubLink url={links?.lab.github_url} branch={links?.branch} />
      </div>
      <div className="menu-separator" />
      <div className="menu-heading">Comes with this lab</div>
      {files.length === 0 ? (
        <p className="menu-empty">This lab lists no files.</p>
      ) : (
        <div role="menu" aria-label="Files that come with this lab">
          {files.map((file) => (
            <div key={file.path} className="file-row">
              <button
                type="button"
                role="menuitem"
                className="menu-file"
                title="Open it beside the lab"
                onClick={() => {
                  close();
                  openFile({ path: file.path, line: null, endLine: null });
                }}
              >
                {file.name}
              </button>
              <GitHubLink url={links?.files[file.path]} branch={links?.branch} />
            </div>
          ))}
        </div>
      )}
      {views.length > 0 && (
        <>
          <div className="menu-separator" />
          <div className="menu-heading">Made by the assistant</div>
          {views.map((view) => (
            <ViewLink key={view.name} name={view.name} className="menu-view" onOpen={close}>
              <Icon name="chart" size={13} /> {view.title}
            </ViewLink>
          ))}
        </>
      )}
      {links?.reason && <p className="menu-empty github-reason">{links.reason}</p>}
    </>
  );
}

/** A link to a file's page on GitHub; nothing while unknown or when there is none. */
function GitHubLink({ url, branch }: { url: string | null | undefined; branch: string | null | undefined }) {
  if (!url) return null;
  return (
    <a
      className="github-link"
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      title={`On GitHub, on ${branch ?? "the pushed branch"}: what was last pushed, not your latest changes`}
    >
      <Icon name="globe" size={12} /> GitHub
    </a>
  );
}
