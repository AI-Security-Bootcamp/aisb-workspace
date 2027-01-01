// The terminal at the bottom of the page: xterm.js showing the server's tmux
// session (see core/terminal.py on the server). Closing the panel only
// detaches from the session; "End session" ends it. Addresses it prints are
// links; one to a server on the machine opens through Workspace (ports/).

import "@xterm/xterm/css/xterm.css";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import { Terminal } from "@xterm/xterm";
import { type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from "react";
import { type ConnectionStatus, serverUrl } from "../connection";
import { useWorkspace } from "../context";
import { relayedLink } from "../ports/address";
import type { Forward } from "../protocol";
import { onThemeChange, themeColour } from "../theme";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import { isAssistantShortcut } from "../ui/keys";

/** What the server says about the session, besides its output. */
type Status =
  | { kind: "connecting" }
  | { kind: "ready"; session: string; environment: string }
  | { kind: "ended" }
  | { kind: "disconnected" }
  | { kind: "unavailable"; message: string };

const HEIGHT_KEY = "aisb-workspace.terminal-height";
const MIN_HEIGHT = 120;

interface TerminalPanelProps {
  forwards: Forward[] | null;
  /** Goes up with every Run or Paste from the page: the panel reconnects then if it is not attached. */
  uses: number;
  /** The page's connection to Workspace: when it comes back after being lost, so does the terminal's. */
  connection: ConnectionStatus;
  /** False in a browser that does not open relayed addresses (ports/check.ts): links then open as printed. */
  relayWorks: boolean;
  /** The Python environment the open lab's code runs in ("" if none); null while no lab is open. */
  labEnvironment: string | null;
  onClose(): void;
}

export default function TerminalPanel({
  forwards,
  uses,
  connection,
  relayWorks,
  labEnvironment,
  onClose,
}: TerminalPanelProps) {
  const workspace = useWorkspace();
  // Read when a link is clicked, which is long after the terminal was set up.
  const forwarded = useRef(forwards);
  forwarded.current = forwards;
  const relaying = useRef(relayWorks);
  relaying.current = relayWorks;
  const host = useRef<HTMLDivElement>(null);
  // The terminal now on screen: a Run or Paste from the page puts the keyboard in it.
  const current = useRef<Terminal | null>(null);
  const [status, setStatus] = useState<Status>({ kind: "connecting" });
  // Bumped to connect again: after the session ended, or the connection was lost.
  const [attempt, setAttempt] = useState(0);
  const [height, setHeight] = useState(() => Number(localStorage.getItem(HEIGHT_KEY)) || 260);
  const [confirmingEnd, setConfirmingEnd] = useState(false);
  const [confirmingRestart, setConfirmingRestart] = useState(false);

  useEffect(() => {
    const terminal = new Terminal({
      fontFamily: themeColour("--mono") || "monospace",
      fontSize: 13,
      cursorBlink: true,
      theme: terminalTheme(),
    });
    const stopFollowingTheme = onThemeChange(() => (terminal.options.theme = terminalTheme()));
    const fit = new FitAddon();
    terminal.loadAddon(fit);
    /**
     * Open an address the terminal printed, in a new tab. One on the machine itself
     * (http://127.0.0.1:7575) opens through Workspace, and clicking it forwards the port if
     * it is not forwarded yet.
     */
    const openLink = (uri: string) => {
      // Where relayed addresses do not open, the address as printed is the one that works,
      // once the participant has forwarded the port over SSH.
      const relayed = relaying.current ? relayedLink(uri) : null;
      if (relayed === null || forwarded.current?.some((forward) => forward.port === relayed.port)) {
        window.open(relayed?.url ?? uri, "_blank", "noopener,noreferrer");
        return;
      }
      // A browser opens a tab only during the click: open it now, and send it on once forwarded.
      const tab = window.open("", "_blank");
      if (tab) tab.opener = null;
      void workspace.addPort(relayed.port).then((added) => {
        if (added) tab?.location.assign(relayed.url);
        else tab?.close();
      });
    };
    terminal.loadAddon(new WebLinksAddon((_event, uri) => openLink(uri)));
    terminal.open(host.current!);
    fit.fit();
    // Ctrl+` toggles the panel (as in VS Code), and another shortcut the assistant: the page handles them, not the shell.
    terminal.attachCustomKeyEventHandler(
      (event) => !(event.ctrlKey && event.key === "`") && !isAssistantShortcut(event),
    );

    const url = serverUrl(`terminal?cols=${terminal.cols}&rows=${terminal.rows}`);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(url);
    socket.binaryType = "arraybuffer";
    let ended = false;
    socket.onmessage = (message) => {
      if (message.data instanceof ArrayBuffer) {
        terminal.write(new Uint8Array(message.data));
        return;
      }
      const event = JSON.parse(message.data as string) as {
        type: string;
        session?: string;
        environment?: string;
        message?: string;
      };
      if (event.type === "ready")
        setStatus({ kind: "ready", session: event.session ?? "", environment: event.environment ?? "" });
      if (event.type === "unavailable") setStatus({ kind: "unavailable", message: event.message ?? "" });
      if (event.type === "ended") {
        ended = true;
        setStatus({ kind: "ended" });
      }
    };
    socket.onclose = () => {
      if (!ended) setStatus((last) => (last.kind === "unavailable" ? last : { kind: "disconnected" }));
    };
    const send = (message: object) => {
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
    };
    const typing = terminal.onData((data) => send({ type: "input", data }));
    const resizing = terminal.onResize(({ cols, rows }) => send({ type: "resize", cols, rows }));
    const fitWhenResized = new ResizeObserver(() => fit.fit());
    fitWhenResized.observe(host.current!);
    terminal.focus();
    current.current = terminal;

    return () => {
      current.current = null;
      stopFollowingTheme();
      fitWhenResized.disconnect();
      typing.dispose();
      resizing.dispose();
      socket.close(); // detaches from the session; it keeps running
      terminal.dispose();
    };
  }, [attempt, workspace]);

  /** Drag the top edge to make the panel taller or shorter. */
  const startResize = (event: ReactPointerEvent) => {
    const startY = event.clientY;
    const startHeight = height;
    const move = (moved: PointerEvent) => {
      const next = Math.max(MIN_HEIGHT, Math.min(window.innerHeight * 0.75, startHeight + startY - moved.clientY));
      setHeight(next);
      localStorage.setItem(HEIGHT_KEY, String(Math.round(next)));
    };
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
  };

  const again = () => {
    setStatus({ kind: "connecting" });
    setAttempt((count) => count + 1);
  };

  // After a Run or Paste, typing goes to the terminal: a pasted command is there to be edited, and
  // Enter must not press the button again. A Run while the session had ended or the connection was
  // lost starts the session on the server: reconnect, so what it runs is in view and nobody runs it
  // twice thinking nothing happened. The new terminal takes the keyboard when it is set up.
  const lastUses = useRef(uses);
  useEffect(() => {
    if (uses === lastUses.current) return;
    lastUses.current = uses;
    if (status.kind === "ended" || status.kind === "disconnected") again();
    else current.current?.focus();
  }, [uses, status.kind]);

  // The session keeps the Python environment it started in; a lab opened since may run in another.
  const otherEnvironment =
    status.kind === "ready" && labEnvironment !== null && status.environment !== labEnvironment
      ? { session: status.environment, lab: labEnvironment }
      : null;
  const restartInLabEnvironment = async () => {
    setConfirmingRestart(false);
    await workspace.endTerminal();
    again(); // the new session starts in the open lab's environment
  };

  // The terminal's own socket cannot tell that it stalled (see connection.ts); the page's
  // connection can. When that one was lost and is back, attach again on a fresh socket,
  // unless the participant ended the session.
  const lastConnection = useRef(connection);
  useEffect(() => {
    const before = lastConnection.current;
    lastConnection.current = connection;
    if (before === "reconnecting" && connection === "open" && status.kind !== "ended") again();
  }, [connection, status.kind]);

  return (
    <section className="terminal-panel" style={{ height }} aria-label="Terminal">
      <div className="terminal-resize" onPointerDown={startResize} aria-hidden="true" />
      <header className="terminal-header">
        <span className="terminal-title">
          <Icon name="terminal" size={14} /> Terminal
          {status.kind === "ready" && (
            <span
              className="terminal-session"
              title="A tmux session: it keeps running when you close this panel or Workspace, and comes back when you open the terminal again"
            >
              tmux session {status.session}
            </span>
          )}
          {status.kind === "ready" && status.environment && (
            <span className="terminal-session" title="The Python environment this terminal session started in">
              {status.environment}
            </span>
          )}
        </span>
        <span className="spacer" />
        {status.kind === "ready" && (
          <button
            type="button"
            className="link"
            title="End the session and everything running in it"
            onClick={() => setConfirmingEnd(true)}
          >
            <Icon name="trash" size={13} /> End session
          </button>
        )}
        <IconButton
          icon="x"
          size={13}
          label="Close the terminal (it keeps running; Ctrl+`)"
          className="icon-button"
          onClick={onClose}
        />
      </header>
      {otherEnvironment && (
        <div className="terminal-environment">
          <span>
            This lab&apos;s code runs <Where environment={otherEnvironment.lab} />, the terminal{" "}
            <Where environment={otherEnvironment.session} />.
          </span>
          <button type="button" className="link" onClick={() => setConfirmingRestart(true)}>
            {restartLabel(otherEnvironment)}
          </button>
        </div>
      )}
      <div className="terminal-body">
        <div ref={host} className="terminal-host" />
        {status.kind !== "ready" && status.kind !== "connecting" && (
          <div className="terminal-message">
            {status.kind === "unavailable" ? (
              <p>{status.message}</p>
            ) : (
              <p>
                {status.kind === "ended" ? "The terminal session ended." : "The connection to the terminal was lost."}{" "}
                <button type="button" className="button" onClick={again}>
                  {status.kind === "ended" ? "Start a new session" : "Reconnect"}
                </button>
              </p>
            )}
          </div>
        )}
      </div>
      {confirmingRestart && otherEnvironment && (
        <ConfirmDialog
          title={`${restartLabel(otherEnvironment)}?`}
          confirmLabel="Start a new session"
          onCancel={() => setConfirmingRestart(false)}
          onConfirm={() => void restartInLabEnvironment()}
        >
          <p>This ends the current session: everything running in it stops, and its history is gone.</p>
        </ConfirmDialog>
      )}
      {confirmingEnd && (
        <ConfirmDialog
          title="End the terminal session?"
          confirmLabel="End session"
          onCancel={() => setConfirmingEnd(false)}
          onConfirm={() => {
            setConfirmingEnd(false);
            void workspace.endTerminal();
          }}
        >
          <p>
            Everything running in it stops, and its history is gone. Closing the panel instead keeps it running for next
            time.
          </p>
        </ConfirmDialog>
      )}
    </section>
  );
}

/** Where code runs: in a virtual environment (its folder), or outside any. */
function Where({ environment }: { environment: string }) {
  return environment ? (
    <>
      in <code>{environment}</code>
    </>
  ) : (
    <>outside any virtual environment</>
  );
}

/** The button that starts the terminal again in the lab's environment. */
function restartLabel({ session, lab }: { session: string; lab: string }): string {
  return lab ? `Start a new session in ${lab}` : `Start a new session without ${session}`;
}

/** The terminal's colours, from the page's theme. */
function terminalTheme() {
  return {
    background: themeColour("--surface"),
    foreground: themeColour("--text"),
    cursor: themeColour("--accent"),
    selectionBackground: themeColour("--accent-soft"),
  };
}
