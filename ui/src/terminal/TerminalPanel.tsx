// The terminal at the bottom of the page: xterm.js showing the server's tmux
// session (see core/terminal.py on the server). Closing the panel only
// detaches from the session; "End session" ends it.

import "@xterm/xterm/css/xterm.css";
import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import { type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from "react";
import { serverUrl } from "../connection";
import { useWorkspace } from "../context";
import { onThemeChange, themeColour } from "../theme";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";

/** What the server says about the session, besides its output. */
type Status =
  | { kind: "connecting" }
  | { kind: "ready"; session: string }
  | { kind: "ended" }
  | { kind: "disconnected" }
  | { kind: "unavailable"; message: string };

const HEIGHT_KEY = "aisb-workspace.terminal-height";
const MIN_HEIGHT = 120;

export default function TerminalPanel({ onClose }: { onClose(): void }) {
  const workspace = useWorkspace();
  const host = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<Status>({ kind: "connecting" });
  // Bumped to connect again: after the session ended, or the connection was lost.
  const [attempt, setAttempt] = useState(0);
  const [height, setHeight] = useState(() => Number(localStorage.getItem(HEIGHT_KEY)) || 260);
  const [confirmingEnd, setConfirmingEnd] = useState(false);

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
    terminal.open(host.current!);
    fit.fit();
    // Ctrl+` toggles the panel (as in VS Code): the page handles it, not the shell.
    terminal.attachCustomKeyEventHandler((event) => !(event.ctrlKey && event.key === "`"));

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
      const event = JSON.parse(message.data as string) as { type: string; session?: string; message?: string };
      if (event.type === "ready") setStatus({ kind: "ready", session: event.session ?? "" });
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

    return () => {
      stopFollowingTheme();
      fitWhenResized.disconnect();
      typing.dispose();
      resizing.dispose();
      socket.close(); // detaches from the session; it keeps running
      terminal.dispose();
    };
  }, [attempt]);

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

/** The terminal's colours, from the page's theme. */
function terminalTheme() {
  return {
    background: themeColour("--surface"),
    foreground: themeColour("--text"),
    cursor: themeColour("--accent"),
    selectionBackground: themeColour("--accent-soft"),
  };
}
