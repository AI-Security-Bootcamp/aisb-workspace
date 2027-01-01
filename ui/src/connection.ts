// The WebSocket to the Workspace server.
//
// The server holds all state, so this class only carries messages: operations
// out, events in, and replies matched to the requests that asked for them. If
// the socket drops it reconnects, and the server then sends the whole lab again.
//
// A connection can also stall without closing: through an SSH port forward, when
// the laptop sleeps or changes network, the socket to the local end stays open
// while nothing gets through. So the page checks that the server still answers
// (`ping`) and, when it does not, gives the socket up and reconnects.

import type { OperationFailure, OperationName, Operations, ReplyEvent, ServerEvent } from "./protocol";

/** `denied`: the server refused this page, which is not at the address Workspace printed. */
export type ConnectionStatus = "connecting" | "open" | "reconnecting" | "denied";

/** The server's close code for a page from another address (see server/access.py). */
const CLOSE_FORBIDDEN = 4403;
const RETRY_DELAYS_MS = [500, 1000, 2000, 4000];
/** After this long without a message from the server, the page asks it for one (`ping`)… */
export const QUIET_BEFORE_PING_MS = 10_000;
/** …and a ping not answered within this long means the connection is dead. */
export const PING_TIMEOUT_MS = 10_000;

/** The server refused an operation; `code` is stable and `message` is written for the participant. */
export class OperationError extends Error {
  constructor(
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

/** A URL on the Workspace server, relative to wherever this page is served from. */
export function serverUrl(path: string): URL {
  return new URL(path, document.baseURI);
}

interface PendingRequest {
  resolve(reply: ReplyEvent): void;
  reject(error: Error): void;
}

export class Connection {
  private socket: WebSocket | null = null;
  private nextRequest = 1;
  private readonly pending = new Map<number, PendingRequest>();
  private failedAttempts = 0;
  /** When the server was last heard from: any message counts. */
  private lastHeard = 0;
  /** When the unanswered ping was sent; null when none is waiting. */
  private pingSentAt: number | null = null;
  private heartbeat: number | undefined;

  constructor(
    private readonly onEvent: (event: ServerEvent) => void,
    private readonly onStatus: (status: ConnectionStatus) => void,
    /** The lab this page shows (its path), sent with every request; null while none is open. */
    private readonly currentLab: () => string | null = () => null,
  ) {
    // A hidden tab's timers run late (about once a minute); check as soon as it is seen again.
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") this.checkAlive();
    });
    this.connect();
  }

  get isOpen(): boolean {
    return this.socket?.readyState === WebSocket.OPEN;
  }

  /**
   * Ask the server to do something, without waiting for the outcome.
   * Returns false if there is no connection: the operation is dropped, because
   * carrying it out whenever the connection returns would come as a surprise.
   */
  send<Name extends OperationName>(op: Name, fields: Operations[Name]["fields"]): boolean {
    if (!this.isOpen) return false;
    this.socket!.send(JSON.stringify({ op, ...fields }));
    return true;
  }

  /** Ask the server to do something and wait for its reply. Rejects with `OperationError` if refused. */
  request<Name extends OperationName>(
    op: Name,
    fields: Operations[Name]["fields"],
  ): Promise<Operations[Name]["reply"]> {
    return new Promise((resolve, reject) => {
      if (!this.isOpen) {
        reject(new OperationError("disconnected", "Not connected to Workspace."));
        return;
      }
      const req = this.nextRequest++;
      this.pending.set(req, {
        resolve: (reply) => {
          if (reply.error) reject(new OperationError(reply.error.code, reply.error.message));
          else resolve(reply as unknown as Operations[Name]["reply"]);
        },
        reject,
      });
      // The server refuses an operation on a lab other than the one named (`lab_changed`):
      // cell ids repeat from lab to lab, and another tab may have just opened a different one.
      const lab = this.currentLab();
      this.socket!.send(JSON.stringify({ op, ...fields, ...(lab === null ? {} : { lab }), req }));
    });
  }

  private connect(): void {
    const url = serverUrl("ws");
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(url);
    this.socket = socket;

    socket.onopen = () => {
      this.failedAttempts = 0;
      this.heard();
      this.heartbeat = window.setInterval(() => this.checkAlive(), QUIET_BEFORE_PING_MS / 2);
      this.onStatus("open");
    };
    socket.onmessage = (message) => {
      this.heard();
      const event = JSON.parse(message.data as string) as ServerEvent | ReplyEvent;
      if (event.type === "reply") {
        this.pending.get(event.req)?.resolve(event);
        this.pending.delete(event.req);
      } else {
        this.onEvent(event);
      }
    };
    socket.onclose = (close) => this.lost(close.code);
  }

  private heard(): void {
    this.lastHeard = Date.now();
    this.pingSentAt = null;
  }

  /**
   * Ask the server for a sign of life after a quiet spell, and give the socket up if a ping
   * goes unanswered. Deadlines count real time, not timer ticks: a tick that comes late (in
   * a hidden tab) sends a ping, and only a ping left unanswered that long gives up.
   */
  private checkAlive(): void {
    if (!this.isOpen) return;
    const now = Date.now();
    if (this.pingSentAt !== null) {
      if (now - this.pingSentAt >= PING_TIMEOUT_MS) this.abandon();
    } else if (now - this.lastHeard >= QUIET_BEFORE_PING_MS) {
      this.pingSentAt = now;
      // No `lab`: a ping is about the connection, not the lab (see server/app.py).
      this.socket!.send(JSON.stringify({ op: "ping", req: this.nextRequest++ }));
    }
  }

  /** Stop using a socket that no longer gets through. Closing a stalled one may never finish, so no waiting. */
  private abandon(): void {
    const socket = this.socket!;
    socket.onopen = socket.onmessage = socket.onclose = null;
    socket.close();
    this.lost(null);
  }

  /** The socket is gone (`code`: why the server closed it, null if this page gave it up). */
  private lost(code: number | null): void {
    window.clearInterval(this.heartbeat);
    this.pingSentAt = null;
    this.failPending({ code: "disconnected", message: "The connection to Workspace was lost." });
    if (code === CLOSE_FORBIDDEN) {
      this.onStatus("denied");
      return;
    }
    this.onStatus("reconnecting");
    this.retry();
  }

  private retry(): void {
    const delay = RETRY_DELAYS_MS[Math.min(this.failedAttempts, RETRY_DELAYS_MS.length - 1)];
    this.failedAttempts += 1;
    window.setTimeout(() => this.connect(), delay);
  }

  private failPending(failure: OperationFailure): void {
    for (const request of this.pending.values()) request.reject(new OperationError(failure.code, failure.message));
    this.pending.clear();
  }
}
