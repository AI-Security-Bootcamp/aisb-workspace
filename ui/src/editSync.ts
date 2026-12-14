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

/** A flush waiting for these edits to be sent. */
interface SentWaiter {
  keys: string[];
  resolve(): void;
}

const keyOf = (id: string, field: string | null) => (field === null ? id : `${id}\n${field}`);

export class EditSync {
  /** Edits waiting for a pause in typing. */
  private readonly pending = new Map<string, PendingEdit>();
  /** Edits sent and not yet answered, counted per source or field. */
  private readonly unanswered = new Map<string, number>();
  /**
   * Cell sources whose newer value waits for the answer to the edit in flight. A source
   * edit says which text it was made from (its base), and until the server's echo of the
   * edit in flight arrives this page does not know the text the next one is made from:
   * sending it at once would have the server apply the first edit's change twice.
   */
  private readonly waiting = new Map<string, EditTarget>();
  private sentWaiters: SentWaiter[] = [];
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

  /**
   * Send now what is still waiting for a pause: all of it, or the edits that `matches` picks.
   * Resolves once all of those are on their way to the server, so a request sent after it
   * (a run) reaches the server after them; a source edit may first wait for an answer.
   */
  flush(matches: (edit: EditTarget) => boolean = () => true): Promise<void> {
    const keys: string[] = [];
    for (const [key, edit] of [...this.pending]) {
      if (!matches(edit)) continue;
      clearTimeout(edit.timer);
      this.pending.delete(key);
      this.transmit(edit.id, edit.field);
      keys.push(key);
    }
    for (const [key, edit] of this.waiting) if (matches(edit)) keys.push(key);
    if (!keys.some((key) => this.waiting.has(key))) return Promise.resolve();
    return new Promise((resolve) => this.sentWaiters.push({ keys, resolve }));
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
    this.waiting.clear();
    this.wakeSentWaiters();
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
    if (field === null && (this.unanswered.get(key) ?? 0) > 0) {
      this.waiting.set(key, { id, field }); // sent once the edit in flight is answered
      return;
    }
    const sentOn = this.connectionNumber;
    this.unanswered.set(key, (this.unanswered.get(key) ?? 0) + 1);
    const answered = () => {
      if (sentOn !== this.connectionNumber) return; // the connection dropped; the edit was sent again
      const left = (this.unanswered.get(key) ?? 1) - 1;
      this.unanswered.set(key, left);
      if (left === 0 && this.waiting.delete(key)) {
        // The echo of the edit in flight has arrived (echoes come before answers), so the
        // newer value now goes out made from the server's current text.
        this.transmit(id, field);
        this.wakeSentWaiters();
        return;
      }
      // The server's echoes of an edit arrive before its answer, so from here on
      // what the server sends for this cell is at least as new as what was typed.
      if (left === 0 && !this.pending.has(key)) this.host.confirmed(id, field);
    };
    this.host.send(id, field, value).then(answered, (error: unknown) => {
      // Not answered if the connection dropped: the edit stays unconfirmed and is sent again.
      if (error instanceof OperationError && error.code === "disconnected") return;
      // Another edit of the same text reached the server first and was kept. This page
      // already offered its author their text back when that edit's echo arrived.
      // Or the edit was for the lab shown before another was opened (lab_changed): it is dropped.
      const quiet = error instanceof OperationError && ["edit_conflict", "lab_changed"].includes(error.code);
      if (!quiet) this.host.failed(error);
      answered();
    });
  }

  /** Let every flush whose edits have all been sent go on. */
  private wakeSentWaiters(): void {
    this.sentWaiters = this.sentWaiters.filter((waiter) => {
      if (waiter.keys.some((key) => this.waiting.has(key))) return true;
      waiter.resolve();
      return false;
    });
  }
}
