// The WebSocket to the Workspace server.
//
// The server holds all state, so this class only carries messages: operations
// out, events in, and replies matched to the requests that asked for them. If
// the socket drops it reconnects, and the server then sends the whole lab again.

import type { OperationFailure, OperationName, Operations, ReplyEvent, ServerEvent } from "./protocol";

/** `denied`: the server refused this browser; it needs the access link. */
export type ConnectionStatus = "connecting" | "open" | "reconnecting" | "denied";

/** The server's close code for a browser without the access cookie (see server/auth.py). */
const CLOSE_FORBIDDEN = 4403;
const RETRY_DELAYS_MS = [500, 1000, 2000, 4000];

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

  constructor(
    private readonly onEvent: (event: ServerEvent) => void,
    private readonly onStatus: (status: ConnectionStatus) => void,
  ) {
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
      this.socket!.send(JSON.stringify({ op, ...fields, req }));
    });
  }

  private connect(): void {
    const url = serverUrl("ws");
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(url);
    this.socket = socket;
    let opened = false;

    socket.onopen = () => {
      opened = true;
      this.failedAttempts = 0;
      this.onStatus("open");
    };
    socket.onmessage = (message) => {
      const event = JSON.parse(message.data as string) as ServerEvent | ReplyEvent;
      if (event.type === "reply") {
        this.pending.get(event.req)?.resolve(event);
        this.pending.delete(event.req);
      } else {
        this.onEvent(event);
      }
    };
    socket.onclose = (close) => {
      this.failPending({ code: "disconnected", message: "The connection to Workspace was lost." });
      if (close.code === CLOSE_FORBIDDEN) {
        this.onStatus("denied");
        return;
      }
      this.onStatus("reconnecting");
      if (opened) this.retry();
      else void this.retryUnlessDenied();
    };
  }

  private retry(): void {
    const delay = RETRY_DELAYS_MS[Math.min(this.failedAttempts, RETRY_DELAYS_MS.length - 1)];
    this.failedAttempts += 1;
    window.setTimeout(() => this.connect(), delay);
  }

  /**
   * A socket that never opened may have been refused: a server that turns a
   * socket away before accepting it cannot pass its close code to the browser.
   * An ordinary request tells a refusal (401) from a server that is not running.
   */
  private async retryUnlessDenied(): Promise<void> {
    try {
      const response = await fetch(serverUrl("files/"), { method: "HEAD", cache: "no-store" });
      if (response.status === 401) {
        this.onStatus("denied");
        return;
      }
    } catch {
      // The server is not reachable at all: keep trying.
    }
    this.retry();
  }

  private failPending(failure: OperationFailure): void {
    for (const request of this.pending.values()) request.reject(new OperationError(failure.code, failure.message));
    this.pending.clear();
  }
}
