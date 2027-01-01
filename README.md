# AISB Workspace

An interface for working through the [AI Security Bootcamp](https://www.aisb.dev/) labs:
instructions and runnable code in one document, with a built-in assistant that explains
before it fixes.

A lab is a plain Python file (see [docs/FILE-FORMAT.md](docs/FILE-FORMAT.md)), so it also
runs in VS Code without Workspace and versions cleanly in git.

## Where the labs are

The bootcamp content is in [AI-Security-Bootcamp/aisb](https://github.com/AI-Security-Bootcamp/aisb).
The labs that open in Workspace are on its
[`aisb-workspace`](https://github.com/AI-Security-Bootcamp/aisb/tree/aisb-workspace) branch, not on
`main`:

- [WORKSPACE.md](https://github.com/AI-Security-Bootcamp/aisb/blob/aisb-workspace/WORKSPACE.md)
  there lists the labs with a Workspace file (Day 0 and 2.1–2.4) and is the participants' guide.
- `aisb_utils/install_workspace.sh` there installs Workspace on a lab machine, by default from this
  repository's `main`.

The labs (`*_workspace.py`) are generated from the sections' `*_solution.py` files, like the
`*_instructions.md` files for working without Workspace.

## Installing

Build a wheel once, on a machine with Node 22 and [uv](https://docs.astral.sh/uv/):

```bash
scripts/build.sh
```

Then install it where the labs run; that machine needs neither Node nor this repository:

```bash
uv tool install dist/aisb_workspace-0.1.0-py3-none-any.whl
```

The wheel contains the interface, and its dependencies include Claude Code for the assistant.

## Running a lab

```bash
aisb-workspace path/to/section2_workspace.py   # open this lab
aisb-workspace                                 # choose a lab in the page
```

Workspace starts in the background, prints its address and returns: closing the terminal, or
losing the SSH connection or the VS Code window, does not stop it, nor the lab's Python and what
it is running. Forward the port again and reload the page. The server's output goes to
`~/.local/state/aisb-workspace/logs/`.

Running `aisb-workspace` again (the next morning, or your partner) prints the address of the one
that is running. Each checkout has one default
Workspace, which a pair of participants can share; `--name <name>` starts another one of its own (see "Working
alone on a copy").

```bash
aisb-workspace list          # this checkout's Workspaces: address, open lab, running or not
aisb-workspace stop          # stop it: the lab is saved, Python stops, the terminal and the assistant's servers end
aisb-workspace stop alice    # the one started with --name alice
```

Your work is saved to `section2_answers.py`, next to the lab. It is made the first time you open
the lab, and opening the lab again opens it. The lab itself (`section2_workspace.py`)
stays as it was handed out, and **Reset to original** in an exercise's menu takes the cell from there.

If the lab is updated while you work on it (a `git pull` brought a fix, say), Workspace says **This lab
was updated**. Your answers stay as they are until you have the assistant merge the update, or merge it yourself.

`--foreground` runs it in the terminal instead, until Ctrl+C, for development.

**Outline** in the top bar lists the lab's sections and marks each exercise as not started, started or
done. An exercise is done once its tests pass and its written answers are filled in; changing the code
afterwards makes it started again until it has been run.

Click the lab's title to open another. Workspace opens labs (files named `*_workspace.py`)
only from the git repository it started in: the lab's, or else the current folder's (the
current folder itself outside a repository). One lab is open at a time; opening another
saves the current one and stops its Python. A lab open in another Workspace of the checkout
cannot be opened too: each would take the other's saves for outside changes. The top bar shows
the checkout, and the name of a Workspace started with `--name`.

From a checkout of this repository, use `uv run aisb-workspace …` after building the interface
(`cd ui && npm install && npm run build`).

Workspace prints its address, `http://localhost:<port>/`; open it in a browser. It always
listens on this machine only (`127.0.0.1`) and has no login, so on a remote machine forward
the port over SSH first. Anyone who can open a
connection on the machine can use it; see `server/access.py` for how pages from other sites
are kept out. Workspace starts listening on a free port starting with 8765 unless `--port` 
is given or configured in the config file. Starting Workspace in the same checkout (and with
the same name) reuses its original port.

The lab's code runs in the Python given with `--python`, else the one in the config file,
else the one named in the lab file, else the active virtual environment, the repository's
`.venv`, or the `python3` on the PATH. That environment needs the `ipykernel` package.

### Settings

`~/.config/aisb-workspace/config.toml` holds the user's own defaults, in TOML. Command-line
flags override them. Lab machines get the file from their setup scripts; without it,
Workspace uses the defaults below. A setting not in this table, or a value of the wrong
kind, stops Workspace with an error that says which.

| Setting     | Value                                                                                                              | Default                                                        | What it does                                                                                                                                                                                      |
| ----------- | ------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `port`      | A number from 1024 to 65535                                                                                        | The port it had before, else the first free one from 8765      | The port the checkout's default Workspace listens on (one started with `--name` finds its own). If it is taken, Workspace stops with an error instead of choosing another. `--port` overrides it. |
| `python`    | The path of a virtual environment or an interpreter: absolute, under `~`, or relative to the lab's repository root | The Python named in the lab file, then the others listed above | The Python the lab's code runs in. `--python` overrides it.                                                                                                                                       |
| `telemetry` | `true` or `false`                                                                                                  | `true`                                                         | Whether Workspace records events for the instructors (below).                                                                                                                                     |

For example, `python = ".venv-day2"` runs every lab in its own repository's `.venv-day2`.

### What Workspace records for instructors

Workspace keeps a log of events on the machine, `~/.local/state/aisb-workspace/events.jsonl`, for
the bootcamp's instructors: runs and test results by exercise, errors by type, use of solutions
and hints, prompts to the assistant and what its answers cost, and Workspace's own errors. It
sends nothing anywhere; the instructors' script copies the log over SSH. Code, outputs and the
terminal are not recorded. `telemetry = false` in the config file turns it off.
[docs/TELEMETRY.md](docs/TELEMETRY.md) lists every event.

### Editing the lab file elsewhere

The lab file can be edited in VS Code, by an agent or by git while Workspace has it open.
Workspace watches the file and takes such changes in cell by cell: a cell changed only in the
file takes the file's version, typing in other cells is kept. Every cell the file changed
carries a bar ("Changed outside Workspace") with Show changes, Revert and Keep, and a notice
says what changed, with Undo. A cell that was being edited here at the same time shows the
file's version, with the edit made here one click away ("Restore mine"). While the file is not
a valid lab (a half-saved edit, a branch without it), Workspace keeps what is on screen and
pauses saving until it is.

### The terminal

**Terminal** in the top bar (or Ctrl+\`) opens a terminal at the bottom of the page, in the
repository's folder. It is a tmux session (`workspace-<repository>`, or
`workspace-<repository>@<name>` for a Workspace started with `--name`): closing the panel leaves
it running, and the next terminal opened shows it again; **End session** or
`aisb-workspace stop` ends it. Shell snippets in the instructions have **Run** (runs them in the terminal) and **Paste**
(puts them there to edit first, e.g. a placeholder) buttons. The terminal needs `tmux`.

The terminal activates the lab's Python environment, so commands like `python`, `pip` and
`inspect` use the same packages as the lab's code. If you switch to a lab that uses a different
environment, a banner in the terminal lets you restart it with the right one.

The assistant can read the terminal (what ran and what it printed), so you can ask it about an
error you see there. It does not type into it: commands it proposes come as shell blocks with the
same Run and Paste buttons, and you decide.

### Opening servers the labs start

A server started in the terminal, such as `inspect view`, listens on the machine, where your
browser cannot reach it. Workspace forwards it: it opens at `http://<port>.localhost:<Workspace's
port>/`, e.g. `http://7575.localhost:8765/`, through the same forwarded port as Workspace. A notice
says when a server starts listening, and clicking an address like `http://127.0.0.1:7575` in the
terminal opens it this way too. **Ports** in the top bar lists what is forwarded: open a port from
there, remove one, or add another (a container's, say). What you add or remove is kept across
restarts of Workspace, in `.aisb-workspace/ports.json` in the repository.

Each port is a site of its own, so a page it serves cannot reach Workspace. This needs a browser
that sends every `*.localhost` name to the computer it runs on, as Chrome, Edge and Firefox do.
Only the ports in the list are relayed. Workspace checks this once a page has connected. In a
browser that does not do it (Safari, say), the notice and **Ports** show instead the SSH command
that forwards the port from your laptop, and its `http://localhost:<port>/` address, and links
in the terminal open as printed.

### Working in pairs

Two people can open the same Workspace, each forwarding the port from their own laptop. They
share the lab, its Python and the assistant's chat. Each is asked for a name once (it is
remembered in the browser; skipping gives "Guest 2"). The top bar shows who is connected,
and each person's name is on the cell they are in; clicking a name goes there. Undo and redo
say who undid what. Both can type in the same cell at once: their edits are merged (with
diff-match-patch). Only where both change the very same text does the later edit win, and a
notice then offers to restore what you typed.

### Working alone on a copy

One Workspace has one lab open for everyone connected to it. To work on your own, choose
**Copy this lab…** in the labs menu (click the lab's title): it writes the lab as it is on
screen to `<lab>_<name>_answers.py` next to it, and shows the command that opens the copy in a
second Workspace, with its own Python and assistant. Files the lab itself writes next to it
(in Day 2, `prompts/` and `logs/`) are shared with the original.

The command it shows is `aisb-workspace --name <name> <copy>`. A Workspace started with
`--name <name>` is one of its own in the same checkout: its own address, terminal session
(`workspace-aisb@<name>`) and list of forwarded ports, so two of them do not paste into each
other's shell or forward each other's servers. Run the command again to find it later, and
`aisb-workspace stop <name>` to stop it.

## The assistant

**Assistant** in the top bar (or Ctrl+Alt+B, on a Mac Cmd+Option+B) shows or hides it.

The built-in assistant is [Claude Code](https://docs.claude.com/en/docs/claude-code), which is
installed with Workspace. It needs credentials in the environment Workspace is started from: a
Claude Code login, or the `ANTHROPIC_*` variables (for example pointing at OpenRouter).
It defaults to Claude Opus at medium effort; change that with `--model` and `--effort`, or
run without it with `--no-assistant`.

It acts as a mentor: it explains first and edits only when asked. Its edits to the lab are
marked for review and can be reverted. It can read files, run commands and read the web as
the participant could, but it is told to keep every action on this machine and to treat the
internet as read-only, and obvious remote actions such as `git push` are refused.

Ask it for a visualisation or a small interactive page, and a button for the page appears in the
chat. A click opens it beside the lab, a Ctrl-click (on a Mac, Cmd-click) in a new tab. Pages stay
listed under **Files**; those that run a server are also under **Ports**, where you can stop them. In
a browser that does not open `*.localhost` addresses, only pages made of a single file work fully.
They are kept in `.aisb-workspace/views/` next to the lab, which git ignores: copy a page's folder
out of there to keep it.

This repository is a proof of concept under active development. See [AGENTS.md](AGENTS.md)
for the principles behind it and how to work on it.
