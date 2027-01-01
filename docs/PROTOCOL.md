# Browser–server protocol

The interface talks to the Workspace server over one WebSocket per browser tab,
at `/ws`. Messages are JSON objects. The server holds all state: a tab that
connects (or reconnects) first receives an `init` event with everything it
needs to draw the lab.

The server only accepts the socket from its own page at a `localhost` address
(see `server/access.py`). From anywhere else it accepts the socket and closes it at
once with code 4403.

## Operations (browser → server)

```json
{"op": "set_source", "id": "c03", "source": "print(1)", "req": 7}
```

`op` names the operation. `req` is optional: when present, the server answers
with a `reply` event carrying the same `req`, plus the fields listed under
"Reply". A refused operation replies with
`{"error": {"code": "...", "message": "..."}}`. The reply is sent after the
events the operation itself caused (for example the `cell_source` event of an
edit), so a tab that has its reply has also seen those events.

A page also sends `lab`, the path of the lab it shows (as in `init`). Operations on
the open lab (its cells, runs, the assistant, `copy_lab`) are refused with
`lab_changed` when `lab` names another one: cell ids repeat from lab to lab, and
another tab may have just opened a different lab. A message without `lab` is not
checked.

A page sends at most one `set_source` per cell at a time: the next waits for the
reply, so its `base` is the source that edit produced.

| Operation | Fields | Reply |
|---|---|---|
| `set_source` | `id`, `source`, `base` (optional: the source the edit was made from; if the cell changed since, the edit is merged into the current source; where both changed the same text, the edit that arrived first is kept and this one is refused with `edit_conflict`) | |
| `set_form_field` | `id`, `name`, `value` | |
| `insert_cell` | `source`, `cell_type` (`code` or `markdown`), `after` (a cell id, `""` for the top, absent for the end) | `id` |
| `delete_cell` | `id` | |
| `move_cell` | `id`, `offset` (negative is up) | |
| `resolve_review` | `id`, `keep` | |
| `keep_all_reviews` | | |
| `undo`, `redo` | | |
| `get_solution` | `id` | `source` (null if there is none) |
| `apply_solution` | `id` | Replaces the cell's top-level definition of the exercise with the reference solution, the rest of the cell kept; a text answer goes into the cell's text field. Refused with `solution_not_placed`, the cell unchanged, unless Python's parser shows exactly what to replace: the code must parse and define the exercise once, on lines of its own. |
| `reset_cell` | `id` | |
| `run` | `ids` | |
| `run_above` | `id` | |
| `run_all` | | |
| `interrupt` | | |
| `restart` | | |
| `input_reply` | `value` | |
| `complete` | `code`, `cursor`, `id` (optional) | `matches`, `types`, `start`, `end` |
| `inspect` | `code`, `cursor`, `id` (optional) | `found`, `text` |
| `locate` | `code`, `cursor`, `id` (optional) | `path`, `line` of the definition of the name under the cursor; empty if it is not in a file |
| `signature` | `code`, `cursor`, `id` (optional) | `signatures`: `{label, params, active, doc}` for the call the cursor is in (`active`: the parameter it is at, or null past the last); empty outside a call |
| `comm` | `msg_type` (`comm_open`, `comm_msg` or `comm_close`), `content`, `buffers` (base64 strings) | |
| `open_widgets` | | `widgets`: a `comm_open` event for every open widget, carrying its current state |
| `file_links` | | Pages on GitHub, on the branch this checkout pushes to: `lab` (`path`, `github_url`) for the lab file, `files` (each listed path → its URL, or null), `branch`, and `reason` why there are no links ("" when there are) |
| `read_file` | `path` (relative to the lab's folder, or absolute), `if_changed` (optional: the `stamp` of the copy the browser has) | `name`, `text`, `stamp` (changes when the file does); only `unchanged: true` when `if_changed` is still its stamp |
| `chat` | `text`, `focused` (the cell the participant is looking at, optional) | |
| `merge_lab_update` | | Asks the assistant to merge the update of the handed-out lab into the open copy (see `lab_update`). Its chat shows a plain request. |
| `lab_update_changes` | | `before` and `after`: the handed-out lab when the copy was made (null if git does not have that version) and now. |
| `dismiss_lab_update` | | Hides the update, on this machine, until the next one. |
| `finish_lab_update` | | The participant merged the update by hand: the copy's header names the new version, and takes over the lab settings that the update changed. |
| `assistant_interrupt` | | |
| `assistant_reset` | | |
| `assistant_models` | | `models`: `{id, name, family, version, efforts, aliases}` for every model the assistant can use, by family, the newest first. `efforts`: the levels it has. `aliases`: other names that stand for it, such as `opus` |
| `assistant_configure` | `model` (an `id` or one of its `aliases`), `effort` (`low`, `medium`, `high`, `xhigh` or `max`) | Applies from the next message on (once no background task is running), in every lab opened until Workspace is restarted |
| `list_labs` | | `labs`: `{path, title, opens, copy}` for every lab Workspace can open, sorted by path, each followed by the personal copies of it (`copy: true`). `path` is relative to the repository Workspace started in; `opens` is the file the work is in: for a handed-out lab its answers file, which is made when the lab is first opened. `title` is null if the lab names none or cannot be read. |
| `open_lab` | `path`, as `list_labs` gives it | The answers file opens, not the handed-out lab itself (except with `--authoring`). Refused with `not_workspace_answers` if a file with that name is there that Workspace did not make. |
| `copy_lab` | `owner` (whose copy: a name) | `path` of the copy (as `list_labs` gives it), `command` that opens it in a Workspace of its own (`aisb-workspace --name <owner> <path>`) |
| `terminal_run` | `code`, `execute` (default true) | Pastes `code` into the terminal's tmux session, starting it if need be, and presses Enter if `execute`. Only at a shell prompt: while another program runs in the foreground, nothing is pasted. Control characters other than tab and newline are left out. Replies `{ran, busy}`: `busy` names the program in the way (then nothing was pasted), or is null. |
| `terminal_end` | | Ends the session; the next terminal opened starts a new one. |
| `stop_server` | `port` | Stops the server the assistant started that listens on the port. |
| `add_port` | `port` | Forwards the port (see `ports`); `invalid_port` for a number that is no port, or Workspace's own. |
| `remove_port` | `port` | Stops forwarding it. A server found in the terminal stays removed until its port closes. |
| `hint_opened` | `cell`, `summary` | Records that a hint was opened, for the instructors (see TELEMETRY.md). |
| `set_name` | `name` (`""` for none) | |
| `set_focus` | `cell` (an id, or null) | |
| `ping` | | Answered as it arrives, even while earlier operations are still under way (see below). |

`copy_lab` writes the open lab, as the tabs show it, to `<lab>_<owner>_answers.py` next to it,
titled "… (2)", or the next number that no lab there has.
`set_name` and `set_focus` say who this tab is and which cell it is working in, for the
others (see `presence`); a browser sends its remembered name again on every connection.
A tab's operations are carried out one at a time, in the order it sent them, except
`ping`. A page sends one after 10 seconds without any message from the server. If it gets
no answer within 10 seconds, the page takes the connection for dead (an SSH tunnel that
stalled, say), drops it and connects again. A ping carries no `lab` and is not recorded.

`list_labs`, `open_lab`, `copy_lab` (refused with `no_lab`), `terminal_run`, `terminal_end`,
`add_port`, `remove_port`, `stop_server`, `hint_opened` (recorded only with a lab open), `set_name`,
`set_focus` and `ping` work while no lab is open; the other operations need an open lab
(without one they are `unknown_operation`). `open_lab` saves and closes the open lab,
then sends every tab an `init` for the new one, before its own reply. Opening the lab
that is already open changes nothing.

Runs, restarts and interrupts return at once; their progress arrives as events.
`interrupt` stops the running cell and drops every run that is still waiting its turn.
`complete`, `inspect` and `locate` are answered by the live kernel when it is idle and
knows the name. Otherwise they, and always `signature`, are answered by reading the code
(jedi, in the lab's Python environment), so they work while a cell runs and for code that
has not been run. `id` names the cell being edited: the code cells above it are read too.

Error codes: `unknown_cell`, `cell_locked`, `invalid_value`, `file_unavailable`,
`kernel_unavailable`, `lab_not_found` (not a lab file inside the repository), `lab_exists` (a copy's file is already there), `terminal_unavailable` (tmux is not installed),
`invalid_lab` (the file cannot be read as a lab), `edit_conflict` (see `set_source`), `lab_changed`
(the operation names a lab that is no longer open), `lab_open_elsewhere` (`open_lab` of a lab
another running Workspace of this checkout has open; the message names it and its address),
`no_lab` (`copy_lab` while no lab is open), `not_workspace_answers` (see `open_lab`), `invalid_port` (`add_port` of a number that is no
port, or Workspace's own), `solution_not_placed`, `bad_request`, `unknown_operation`,
`internal_error`.

## Events (server → browser)

Every event has a `type`.

| Type | Fields | Sent when |
|---|---|---|
| `init` | `tab`, `assistant`, `instance`, and everything in `notebook` below | A tab connects, or another lab was opened. `tab` identifies it. `assistant` is `{chat, running, background_tasks, model, effort}`, or `null` when Workspace runs without an assistant. `instance` is `{checkout, name, interface}`: which Workspace this is, for the page to show (`checkout` as `~/aisb` in the home directory; `name` `""` for the checkout's default one; `interface` the name of the interface's script, for a page left open across an update to tell that it is out of date). An `init` with another `path` is another lab: nothing of the last one carries over. |
| `no_lab` | `tab`, `instance` | A tab connects while no lab is open (Workspace was started without one). |
| `presence` | `people`: `{tab, name, colour, cell}` for every connected tab, this one included | Someone joins, leaves, renames, or moves to another cell. `name` is `Guest N` for a tab that gave none; `colour` is an index into the interface's palette. |
| `ports` | `forwards`: `{port, label, added, listening, server}` for every forwarded port, by port number | A tab connects, and whenever the list changes. `label` is the listening program's command line, shortened (`""` if unknown); `added` is true for a port the participant added rather than one found in the terminal; `listening` is whether anything listens on it now; `server` is `{lab, name}` if the assistant started it for the view `name` of that lab, else null. The page opens a port at `http://<port>.localhost:<Workspace's port>/`. |
| `undone` | `direction` (`undo` or `redo`), `by` (the tab that asked), `changed`, `added` (cell ids), `removed` (a count) | An undo or redo, sent after the `notebook` event that carries its result: with two people in one lab, it may have undone the other's change. |
| `notebook` | `title`, `path`, `cells`, `files`, `views` (as in the event of that name), `kernel`, `diagnostics`, `authoring`, `can_undo`, `can_redo`, `input_request` (the `input_request` event that is still unanswered, or null), `save_problem` (why the lab is not being saved, or `""`), `environment` (the Python virtual environment the lab's code runs in, relative to the repository when inside it, or `""`), `lab_update` (as in the event of that name) | The structure changed (insert, delete, move, undo, restart). Replaces the tab's whole state. |
| `cell_source` | `id`, `source`, `review_baseline`, `form`, `form_broken`, `actor`, `origin`, `can_undo`, `can_redo` | A cell's source changed. `origin` is the tab that made the edit; that tab ignores the echo. |
| `lab_reloaded` | `changed`, `added` (cell ids), `removed` (a count), `conflicts` (ids of changed cells that were also being edited here) | Another program changed the lab file and Workspace took the change in, as one undo step. The `notebook` event before it carries the cells; each changed or added cell awaits review with `review_by` `outside` or `outside_conflict`. |
| `views` | `views`: `{name, title, revision, kind, unframed}` for every page the assistant made for the lab | One was added or changed. `kind`: `files` opens at `http://view-<name>.localhost:<Workspace's port>/`, `server` at its port in the `ports` list. `unframed`: its server forbids showing it in a frame, so it opens in a new tab. `revision` grows when it is shown again, so an open page is out of date. |
| `lab_update` | `lab_update`: `{version, restart}`, or null | The handed-out lab was updated after this copy of it was made, or the update was merged or put off (null). `restart`: its tests or helper files changed since Python started. |
| `cell_run` | `id`, `status`, `execution_count`, `executed_source`, `run_ok`, `run_by`, `run_started_at`, `has_run`, `worked_source` | A cell was queued, started or finished. |
| `cell_output` | `id`, `changes` | A cell's outputs changed. |
| `input_request` | `id`, `prompt`, `password` | Running code called `input()`. Answer with `input_reply`. |
| `input_answered` | `id` | The waiting `input()` call of that cell was answered (by any tab). |
| `kernel` | `status` (`starting`, `idle`, `busy`, `restarting`, `failed`), `message` | The kernel's state changed. `failed` covers a kernel that could not start and one that died; `message` says which and what to do. |
| `diagnostics` | `diagnostics`: cell id → findings | Lint findings changed. |
| `saved` | | The lab file holds what the tabs show: Workspace wrote it, or took in what another program wrote. |
| `save_failed` | `message` | The lab could not be saved, or saving is paused because the lab file is gone or no longer a valid lab (it resumes by itself). Shown until a `saved` event or a snapshot with an empty `save_problem`. |
| `comm` | `msg_type`, `content`, `metadata`, `buffers` (base64 strings) | The kernel sent a comm message (see "Widgets"). |
| `reply` | `req`, reply fields or `error` | An operation with `req` finished. |
| `chat_item` | `item` | A chat item was added or changed; replace the item with the same `id`. |
| `chat_delta` | `id`, `text` | More text for the assistant message being written. |
| `assistant_state` | `running`, `background_tasks`, `model`, `effort` | One of them changed. `running`: the assistant is working on a reply. `background_tasks`: how many commands and subagents it left running in the background. |
| `chat_reset` | | The conversation was cleared. |

### Cells

A cell in `cells`:

| Field | Meaning |
|---|---|
| `id` | Stable while Workspace runs, e.g. `c03`. |
| `cell_type` | `code` or `markdown`. |
| `source`, `title`, `options` | As in the lab file (see FILE-FORMAT.md). |
| `locked` | Instruction cell: cannot be edited, moved or deleted. |
| `review_baseline` | The source before changes that await review; `null` if nothing does. Reverting goes back to it. |
| `review_by` | Who made the change under review: `assistant`, `outside` (another program, through the lab file), or `outside_conflict` (the file changed a cell that was also being edited here; `review_baseline` then holds the edit made here). `null` if nothing awaits review. |
| `review_added` | The cell itself is new (added by the assistant or in the lab file) and awaits review; reverting removes the cell. |
| `form` | `null`, or `{title, description, fields}` for a form cell. |
| `form_broken` | The cell has form fields but its code does not parse just now, which is why `form` is `null`. The interface keeps showing the last form, disabled. |
| `has_solution` | A reference solution can be shown. |
| `has_original` | The cell can be reset to how the handed-out lab has it now (`reset_cell`). |
| `status` | `idle`, `queued` or `running`. |
| `outputs` | Outputs in Jupyter notebook (nbformat) form. |
| `outputs_are_old` | The outputs were restored from an earlier run of Workspace; the cell has not run in the current kernel. |
| `execution_count`, `run_by` | Of the last run. |
| `run_started_at` | When the last run started, in seconds since the epoch; `null` if the cell has not run. |
| `executed_source` | The source that last ran in this kernel; `null` if the cell has not run. Differs from `source` once the cell is edited. |
| `run_ok` | Whether that run finished without error; `null` while running or if not run. |
| `has_run` | The cell was ever run, also in an earlier kernel. |
| `worked_source` | The source that last ran without an error, also in an earlier kernel; `null` if none did, or if it then failed. An exercise run as it was handed out does not count. |

### Chat items

Every item has an `id` and a `kind`:

| Kind | Fields |
|---|---|
| `user` | `text`, `cell` (the focused cell, or null) |
| `assistant` | `text`, `streaming` (true while it is being written) |
| `tool` | `name`, `input`, `status` (`running`, `ok`, `error`, `cancelled`), `result` (text, once finished) |
| `error` | `text` |
| `turn_end` | `duration_ms`, `cost_usd`, `interrupted` |
| `view` | `name`, `title`: a page the assistant made, for the participant to open (see the `views` event) |
| `notice` | `text` (a remark from Workspace itself, e.g. that it was restarted) |

Notebook tools appear with their short names (`run_cells`, `edit_cell`, …);
Claude Code's own tools keep theirs (`Read`, `Bash`, `WebFetch`, …).

### Output changes

`cell_output.changes` is a list applied in order to the cell's `outputs`:

| Change | Effect |
|---|---|
| `{"kind": "clear"}` | Remove all outputs. |
| `{"kind": "append", "output": {...}}` | Add an output at the end. |
| `{"kind": "append_text", "index": 2, "text": "..."}` | Add text to the stream output at `index`. |
| `{"kind": "replace", "index": 2, "output": {...}}` | Replace the output at `index`. |

Changes are buffered for 50 ms, so a print loop arrives as a few updates per
second, also while it keeps printing. A buffer leaves out changes that later ones
in it undo: everything before its last `clear`, and earlier changes to an output
it replaces. A snapshot (`init`, `notebook`) is sent only after the buffered
changes, so it never contains output that a later `cell_output` adds again.

## Widgets

Interactive widgets (ipywidgets) keep a model in the kernel and a view in the
browser in step through Jupyter "comm" messages. The server relays them
unchanged in both directions: `comm` events carry the kernel's `comm_open`,
`comm_msg` and `comm_close` messages, and the `comm` operation sends the
browser's. Binary buffers travel as base64 strings.

A browser that connects after widgets were created asks for `open_widgets` and
treats each entry as a `comm_open` event it has just received. The server keeps
every widget's state for this, so it can answer while the kernel is busy running
a cell. When the kernel restarts (a `kernel` event with status `restarting`),
all widgets are gone.

One more part is not a plain relay: output captured by an `Output` widget (which
`interact` relies on) is collected by the server, which sends the widget's new
`outputs` state to browsers as a `comm_msg` update, and to the kernel once
capturing ends. Such output does not appear in `cell_output`.

## Other routes

| Route | Serves |
|---|---|
| `/` | The interface. |
| `/terminal?cols=&rows=` (WebSocket) | The terminal panel, attached to the repository's tmux session. The server first sends `{"type": "ready", "session", "environment"}` (`environment`: the one the session started in, as in `notebook`) (or `{"type": "unavailable", "message"}` without tmux), then the session's output as binary frames, and `{"type": "ended"}` if the session ends. The browser sends `{"type": "input", "data"}` and `{"type": "resize", "cols", "rows"}`. Closing it detaches; the session keeps running. |
| Host `view-<name>.localhost` | The files of that view of the open lab; otherwise a page saying it is not open. WebSockets are refused. |
| Host `<port>.localhost` | Port `<port>` on this machine, relayed (HTTP and WebSockets), if it is in the `ports` list; otherwise a page saying it is not forwarded. |
| `/files/<path>` | Files in the open lab's folder, for images in instructions; 404 while no lab is open. |
| `GET /.aisb-workspace/instance` | Which Workspace this is, as JSON: `checkout` (its path), `name`, `pid`, `version`, `lab` (the open lab's path in the checkout, or null), `started_at`, `tabs` (how many are connected). The command line asks this of a remembered port to learn whether that instance is running. Read-only, and never on a `<port>.localhost` host. |
