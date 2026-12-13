// Getting what is typed to the server: a moment after the last keystroke, in
// order, and again after the connection was lost.
//
// An edit here is "this cell's source" or "this form field": the value itself
// lives in the page's state (see store.ts), marked unconfirmed until the server
// has answered. This class decides when to send it and when it counts as
// confirmed. It knows nothing of the page or the socket: both come in as a
// host, which is what lets every rule in here be tested with a fake clock.

import { OperationError } from "./connection";
import type { FieldValue } from "./protocol";

/** What an edit is of: a cell's source (`field: null`) or one of its form fields. */
export interface EditTarget {
  id: string;
  field: string | null;
}

export interface EditSyncHost {
  /** Whether anything can be sent right now. */
  isConnected(): boolean;
  /** The value typed here that the server has not confirmed; undefined if there is none (any more). */
  unconfirmedValue(id: string, field: string | null): FieldValue | undefined;
  /** Send the value to the server. Resolves when the server has answered; rejects if it refused or the connection dropped. */
  send(id: string, field: string | null, value: FieldValue): Promise<unknown>;
  /** The server has dealt with everything sent for this edit, and nothing newer is waiting. */
  confirmed(id: string, field: string | null): void;
  /** The server refused an edit. */
  failed(error: unknown): void;
}

interface PendingEdit extends EditTarget {
  timer: ReturnType<typeof setTimeout>;
}

const keyOf = (id: string, field: string | null) => (field === null ? id : `${id}\n${field}`);

export class EditSync {
  /** Edits waiting for a pause in typing. */
  private readonly pending = new Map<string, PendingEdit>();
  /** Edits sent and not yet answered, counted per source or field. */
  private readonly unanswered = new Map<string, number>();
  /** Counts connections, so an answer that belongs to an earlier one can be told apart. */
  private connectionNumber = 0;

  constructor(private readonly host: EditSyncHost) {}

  /** An edit was made: send its value once `delay` ms pass without another (0: at once). */
  schedule(id: string, field: string | null, delay: number): void {
    const key = keyOf(id, field);
    clearTimeout(this.pending.get(key)?.timer);
    if (delay === 0) {
      this.pending.delete(key);
      this.transmit(id, field);
      return;
    }
    const timer = setTimeout(() => {
      this.pending.delete(key);
      this.transmit(id, field);
    }, delay);
    this.pending.set(key, { id, field, timer });
  }

  /** Send now what is still waiting for a pause: all of it, or the edits that `matches` picks. */
  flush(matches: (edit: EditTarget) => boolean = () => true): void {
    for (const [key, edit] of [...this.pending]) {
      if (!matches(edit)) continue;
      clearTimeout(edit.timer);
      this.pending.delete(key);
      this.transmit(edit.id, edit.field);
    }
  }

  /**
   * The connection is a new one. Whatever was waiting or in flight on the old
   * one is forgotten, and `unconfirmed` (every edit the page still holds as
   * unconfirmed) is sent again.
   */
  reconnected(unconfirmed: Iterable<EditTarget>): void {
    for (const edit of this.pending.values()) clearTimeout(edit.timer);
    this.pending.clear();
    this.unanswered.clear();
    this.connectionNumber += 1;
    for (const { id, field } of unconfirmed) this.transmit(id, field);
  }

  /** Send the current value of an unconfirmed edit, and report it confirmed once the server has answered. */
  private transmit(id: string, field: string | null): void {
    const value = this.host.unconfirmedValue(id, field);
    // Nothing to send if someone else's edit replaced it. Without a connection the
    // edit stays unconfirmed, and is sent when the connection is back.
    if (value === undefined || !this.host.isConnected()) return;

    const key = keyOf(id, field);
    const sentOn = this.connectionNumber;
    this.unanswered.set(key, (this.unanswered.get(key) ?? 0) + 1);
    const answered = () => {
      if (sentOn !== this.connectionNumber) return; // the connection dropped; the edit was sent again
      const left = (this.unanswered.get(key) ?? 1) - 1;
      this.unanswered.set(key, left);
      // The server's echoes of an edit arrive before its answer, so from here on
      // what the server sends for this cell is at least as new as what was typed.
      if (left === 0 && !this.pending.has(key)) this.host.confirmed(id, field);
    };
    this.host.send(id, field, value).then(answered, (error: unknown) => {
      // Not answered if the connection dropped: the edit stays unconfirmed and is sent again.
      if (error instanceof OperationError && error.code === "disconnected") return;
      this.host.failed(error);
      answered();
    });
  }
}
