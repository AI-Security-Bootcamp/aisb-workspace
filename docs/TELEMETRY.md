# Telemetry: what Workspace records for instructors

Workspace appends one JSON object per line to `~/.local/state/aisb-workspace/events.jsonl`
(under `$XDG_STATE_HOME` if set) on the machine it runs on. Nothing is sent anywhere: the
bootcamp's `instructor_setup/telemetry.py` copies the file over SSH and builds the
instructors' reports. A log that passes 50 MB is renamed `events-<time>.jsonl` and a new
one started. Several Workspace processes can write to one log.

Recording is on by default. `telemetry = false` in `~/.config/aisb-workspace/config.toml`
turns it off. The code is `src/aisb_workspace/core/telemetry.py`.

**Recorded:** the participant's prompts to the assistant, test names and results, error
types, which exercise each event belongs to, and the use of solutions and hints.
**Not recorded:** code, cell outputs, terminal contents, file contents, the assistant's
answers. Error messages are left out, because they can hold anything (an API error quotes
the key), except for assertion messages (a failed test's, or an `AssertionError` a cell ended
with) and those of Workspace's own problems: a lab that cannot be saved, a kernel that failed,
an assistant error, and Workspace's own errors, with their tracebacks (see the events below).

## Fields of every event

| Field | |
|---|---|
| `v` | Schema version: 1. |
| `ts` | When, in UTC: `2026-12-14T15:04:05.123Z`. |
| `type` | One of the types below. |
| `host`, `user` | The machine's host name and the system user Workspace runs as. |
| `repo` | The repository Workspace was started in. Pairs sharing an account have one each. |
| `instance` | Which of the repository's Workspaces: `""` for its default one, else the name it was started with (`--name`). |
| `pid` | The Workspace process. |

Events about the open lab add `lab`, the path of the handed-out lab (`*_workspace.py`) in the
repository, and `file`, the path of the answers file the work is in: pairs and personal copies
have the same `lab`. Events about a cell add
`cell` (its id) and `exercise`: the number of the last `Exercise N` heading at or above
it (`"2.2.1"`, `"0.4"`, `"2.2.1a"`), or null before the first.

## Event types

| Type | Fields | When |
|---|---|---|
| `workspace_started` | `version`, `port` | Workspace started. |
| `workspace_stopped` | | Workspace stopped (not written if it was killed). |
| `tabs` | `count` | A browser tab connected or left: how many are connected now. |
| `lab_opened` | `commit` (the repository's, or null) | A lab was opened. |
| `cell_edited` | `by` (`participant` or `assistant`) | A cell was edited; at most once a minute per cell. |
| `cell_run` | `ok`, `by`, `duration_s`, `tests`, `error` | A cell finished running. `tests`: `{name, passed}` for each test that aisb_utils' `@report` printed; a failed one adds `message`, the first line of its assertion (at most 300 characters). `error`: null, or `{type}` plus `module` for a missing module or `message` for an `AssertionError`. |
| `solution_viewed`, `solution_applied`, `cell_reset` | | The participant looked at a cell's solution, put it in, or reset the cell. |
| `lab_update_offered`, `lab_update_merged`, `lab_update_dismissed` | `version` (git's ID for the lab's content) | The handed-out lab was updated and the participant was told; the update was merged into their answers (by the assistant or by hand); they chose "Not now". |
| `view_opened` | `kind` (`files`, or `server` for one that runs a server) | A page that the assistant made for the lab was opened; once per page while the lab is open. |
| `hint_opened` | `summary` (the hint's title) | A `<details>` block in the lab's text was opened. |
| `assistant_prompt` | `text` (at most 20,000 characters) | The participant sent the assistant a message. `cell` is the cell they had focused, if any. |
| `assistant_turn` | `duration_s`, `cost_usd`, `interrupted`, `tools` (calls per tool name), `tool_errors`, `denials` (calls auto mode refused) | The assistant finished answering. |
| `assistant_error` | `message` | The assistant failed (no connection, no key, …). |
| `kernel_failed` | `message` | Python could not start or died. |
| `kernel_restarted` | | Python was restarted. |
| `save_failed` | `message` | The lab could not be saved. |
| `workspace_error` | `logger`, `message`, `error_type`, `traceback` (its last 4,000 characters) | Workspace itself hit an error (a bug, or a broken environment). |
